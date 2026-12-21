"""Focused residual collection and inheritance evidence, with no private output values."""
from collections import Counter
import json
from .central_tool import CONFIG_MODULES, NETWORK_PERSONAS, ALPHA, APIError, annotated_committed_local
from .coverage_diagnostics import raw_shape, safe_status
from .standard_evidence import collection_count_qualified
from .targeted_device_review import target_scope

MODULES=("system-info","roles","aaa-profile")
PAGINATION={"complete","request_failed","read_failed","schema_changed","count_changed",
            "count_or_offset_changed","duplicate_records","duplicate_or_invalid_identity",
            "initial_response_changed","page_limit_reached","repeated_page","pagination_exhausted"}

def metadata_shape(raw, identity):
    shape, rows, identities=raw_shape(raw,(identity,))
    result={"shape":shape,"rows":rows,"rows_with_identity":identities,"counts":{}}
    if not isinstance(raw,dict):
        return result
    meta=raw.get("metadata")
    result["metadata_state"]="object" if isinstance(meta,dict) else "unqualified" if "metadata" in raw else "missing"
    if not isinstance(meta,dict):
        return result
    counts=meta.get("count_objects_in_module")
    result["object_counts_state"]="object" if isinstance(counts,dict) else "unqualified" if "count_objects_in_module" in meta else "missing"
    for source,fields,prefix in ((meta,("total","count","limit","offset"),""),
                                  (counts,("ANY","LOCAL","SHARED"),"objects.")):
        if not isinstance(source,dict):
            continue
        for key in fields:
            if key in source:
                v=source[key]
                result["counts"][prefix+key]={"state":"integer" if type(v) is int and v>=0 else "null" if v is None else "unqualified",
                                              "value":v if type(v) is int and v>=0 else None}
    return result

def view_evidence(view, identity):
    pagination=view.get("pagination_status")
    error=view.get("http_error")
    profiles=view.get("profiles")
    result={"status":safe_status(view.get("status")),"count_confirmed":collection_count_qualified(view),
            "observed_profiles":len(profiles) if isinstance(profiles,dict) else None,
            "pagination":pagination if isinstance(pagination,str) and pagination in PAGINATION else "not_recorded",
            "http_error":error if type(error) is int and 400<=error<=599 else None,
            "raw":metadata_shape(view.get("raw"),identity)}
    if "initial_raw" in view:
        result["initial_raw"]=metadata_shape(view["initial_raw"],identity)
    if "alternate_raw" in view:
        result["alternate_raw"]=metadata_shape(view["alternate_raw"],identity)
    pages=view.get("raw_pages",[])
    result["saved_page_count"]=len(pages) if isinstance(pages,list) else None
    # Raw continuation fields can differ from the first page. Bound output
    # to the first three stored shapes; never export raw field names or values.
    if isinstance(pages,list):
        result["first_page_shapes"]=[metadata_shape(p,identity) for p in pages[:3]]
    return result

def saved_gap_evidence(bundle):
    groups=Counter()
    def add(persona,module,side,view):
        evidence=view_evidence(view,CONFIG_MODULES[module][0])
        groups[persona,module,side,json.dumps(evidence,sort_keys=True)]+=1
    for persona,entry in bundle.get("results",{}).items():
        if persona not in NETWORK_PERSONAS:
            continue
        scopes=Counter(str(s.get("id")) for s in entry.get("scopes",[]) if isinstance(s,dict))
        devices={str(s.get("id")) for s in entry.get("scopes",[]) if isinstance(s,dict) and s.get("kind")=="device"}
        for module in MODULES:
            records=entry.get("modules",{}).get(module,{}).get("scope_results",[])
            identities=Counter(str(r.get("scope")) for r in records if isinstance(r,dict))
            for record in records:
                if not isinstance(record,dict):
                    continue
                sid=str(record.get("scope"))
                if sid not in devices or scopes[sid]!=1 or identities[sid]!=1 or record.get("scope_kind")!="device":
                    continue
                for side in ("local","effective"):
                    view=record.get(side+"_view")
                    if isinstance(view,dict):
                        add(persona,module,side,view)
    library=[]
    for module,view in sorted((bundle.get("library") or {}).get("modules",{}).items()):
        if module not in CONFIG_MODULES or not isinstance(view,dict):
            continue
        evidence=view_evidence(view,CONFIG_MODULES[module][0])
        library.append({"module":module,"status":evidence["status"],"count_confirmed":evidence["count_confirmed"],
                        "raw":evidence["raw"]})
    from .workbench_sprint_acceptance import prospective_sample
    return {"device_collection_shapes":[{"persona":persona,"module":module,"view":side,
                "observations":n,**json.loads(raw)} for (persona,module,side,raw),n in sorted(groups.items())],
            "library_collection_shapes":library,
            "prospective_blocker_sample":prospective_sample(bundle),
            "central_api_requests":0,"complete":False,"safe_to_apply":False}

def local_empty_followup(client,bundle,current,persona,scope):
    _,serial=target_scope(bundle["results"],persona,scope)
    _,fresh_serial=target_scope(current,persona,scope)
    if serial!=fresh_serial or client.base!=bundle["region"]:
        raise ValueError("Selected scope changed")
    result=[]
    for module in ("roles","aaa-profile"):
        if persona not in CONFIG_MODULES[module][1]:
            continue
        records=[r for r in bundle["results"][persona].get("modules",{}).get(module,{}).get("scope_results",[])
                 if isinstance(r,dict) and str(r.get("scope"))==scope and r.get("scope_kind")=="device"]
        if len(records)!=1:
            result.append({"module":module,"status":"saved_selector_unqualified"})
            continue
        local=records[0].get("local_view",{})
        if not isinstance(local,dict) or local.get("status")!="empty_object" or collection_count_qualified(local):
            result.append({"module":module,"status":"not_an_unqualified_empty"})
            continue
        identity=CONFIG_MODULES[module][0]
        if "alternate_raw" in local:
            raw=local["alternate_raw"]
            source="saved_alternate"
        else:
            # One existing documented committed/detailed ANY selector,
            # different from the earlier filtered LOCAL empty read.
            try:
                raw=client.get(ALPHA+"/"+module,**{"view-type":"LOCAL","scope-id":scope,
                    "device-function":persona,"effective":"false","detailed":"true"})
                source="fresh_unfiltered_committed"
            except APIError as exc:
                if exc.status in (401,429):
                    raise
                result.append({"module":module,"status":"request_rejected","http_error":exc.status})
                continue
            except (RuntimeError,OSError,ValueError):
                result.append({"module":module,"status":"read_failed"})
                continue
        recovered=annotated_committed_local(raw,identity)
        alternate_evidence=local.get("alternate_evidence",{}) if source=="saved_alternate" else {}
        qualification=(recovered.get("status")=="list_parsed"
                       and collection_count_qualified(recovered)
                       and (not alternate_evidence or alternate_evidence.get("pagination_status") in (None,"complete")))
        result.append({"module":module,"status":"observations_collected","source":source,
            "shape":metadata_shape(raw,identity),"local_count_qualified":qualification,
            "qualified_local_profiles":len(recovered["profiles"]) if qualification else None})
    return {"rows":result,"complete":False,"safe_to_apply":False}

def write_operator_exports(workspace,name,bundle,directory):
    from .customer_assessment import report_view
    from .central_tool import write_private_text
    from .private_xlsx import customer_assessment_xlsx, write_private_workbook
    directory.mkdir(mode=0o700, parents=False, exist_ok=False)
    html=report_view(workspace,{"snapshot":name},standalone=True)
    data=customer_assessment_xlsx(workspace.assessment_snapshot(bundle),bundle=bundle)
    write_private_text(directory / "customer-assessment.html", html)
    write_private_workbook(directory / "customer-assessment.xlsx", data)
    return {"printable_report_written":True,"xlsx_written":True,
            "operator_usability_verified":False}
