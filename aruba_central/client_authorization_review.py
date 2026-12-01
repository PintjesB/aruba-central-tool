"""Opt-in, single-client Central monitoring and captured NAC evidence.

Vendor contracts:
https://developer.arubanetworks.com/new-central/reference/getclientdetails
https://developer.arubanetworks.com/new-central/reference/listunifiedclients
https://developer.arubanetworks.com/new-central/reference/eventlistv1
No tenant-wide client enumeration, writes, inferred authentication decision or raw event payload export.
"""
import argparse,getpass,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import quote
from .central_tool import Central,APIError,health_serial,parse_reference_ids,write_private
from .live_collection_probe import qualified_scopes
from .nac_review import normalized_mac,nac_review
from .nac_authorization import policy_review
from .destination_review import DestinationEvidence

FIELDS=("status","clientConnectionType","connectedDeviceSerial","port","role","wlanName","vlanId","lastSeenAt","connectedAt")
EVENT_FIELDS=("eventId","eventName","category","sourceType","severity","timeAt")

def observed_client(payload,mac):
    if not isinstance(payload,dict) or normalized_mac(payload.get("macAddress"))!=mac:
        return {"status":"response_identity_unqualified","fields":{}}
    fields={k:payload[k] for k in FIELDS if isinstance(payload.get(k),str) and payload[k] or k=="vlanId" and type(payload.get(k)) is int}
    return {"status":"exact_client_observed","fields":fields}

def read_client_details(client,normalized):
    """One exact MAC; alternate encoding only on selector rejection."""
    if normalized_mac(normalized)!=normalized or len(normalized)!=12:
        raise ValueError("Unqualified normalized MAC")
    selector=":".join(normalized[i:i+2] for i in range(0,12,2))
    attempts=[]
    for label,path in (("literal_colons",selector),("encoded_colons",quote(selector,safe=""))):
        try:
            payload=client.get("/network-monitoring/v1/clients/"+path)
        except APIError as exc:
            attempts.append({"encoding":label,"http_status":exc.status})
            if label=="literal_colons" and exc.status in (400,404):continue
            return {"status":"request_rejected","http_error":exc.status,"fields":{},"attempts":attempts}
        except (RuntimeError,OSError,ValueError):
            return {"status":"read_failed","fields":{},"attempts":attempts}
        attempts.append({"encoding":label,"http_status":200})
        result=observed_client(payload,normalized)
        # Record only known structural categories, never response values.
        result["response_shape"]={"object":isinstance(payload,dict),
                                  "mac_field_returned":isinstance(payload,dict) and "macAddress" in payload,
                                  "known_field_count":sum(k in payload for k in FIELDS) if isinstance(payload,dict) else 0}
        return {**result,"attempts":attempts}
    raise AssertionError("Unreachable selector state")


def scoped_client_lookup(client,normalized,*,site=None,serial=None,max_pages=5,choose=None):
    """Documented scoped list, retain only the exact selected MAC.

    No undocumented MAC filter, no tenant-wide query, no absence inference
    from a bounded list or server default connected status.
    """
    if bool(site)==bool(serial) or type(max_pages) is not int or not 1<=max_pages<=5:
        raise ValueError("Select exactly one site or device for scoped lookup")
    if choose is None and (not isinstance(normalized,str) or normalized_mac(normalized)!=normalized or len(normalized)!=12):
        raise ValueError("Invalid MAC")
    if choose is not None and normalized is not None:raise ValueError("Select a MAC or use the local picker")
    if site and (not isinstance(site,str) or not site.isascii() or not site.isdigit()):raise ValueError("Invalid site selector")
    if serial and health_serial({"serialNumber":serial})!=serial:raise ValueError("Invalid device selector")
    selector={"site-id":site} if site else {"serial-number":serial}
    result={"status":"scoped_lookup_unqualified","fields":{},"pages":0,
            "rows_examined":0,"http_status":None,"complete":False,"mac_field_rows":0,"valid_mac_rows":0,"selectable_clients":0}
    cursor="1";seen=set();matches=[];candidates={};seen_macs=set();duplicate=set()
    for _ in range(max_pages):
        try:payload=client.get("/network-monitoring/v1/clients",**selector,limit=100,next=cursor,
                               filter="status eq 'Connected'",sort="macAddress asc")
        except APIError as exc:return {**result,"status":"scoped_lookup_rejected","http_status":exc.status}
        except (RuntimeError,OSError,ValueError):return result
        result["pages"]+=1
        result["http_status"]=200
        if not isinstance(payload,dict):return result
        lists=[payload[k] for k in ("items","clients") if k in payload]
        if len(lists)!=1 or not isinstance(lists[0],list) or len(lists[0])>100 or any(not isinstance(row,dict) for row in lists[0]):return result
        rows=lists[0]
        result["rows_examined"]+=len(rows)
        for row in rows:
            mac=normalized_mac(row.get("macAddress"))
            result["mac_field_rows"]+=int("macAddress" in row)
            result["valid_mac_rows"]+=int(mac is not None)
            if choose is not None and mac is not None:
                if mac in seen_macs:duplicate.add(mac)
                seen_macs.add(mac)
                if not serial or row.get("connectedDeviceSerial") in (None,"",serial):
                    candidates[mac]={"mac":mac,"name":row.get("clientName") if isinstance(row.get("clientName"),str) else "",
                                     "fields":observed_client(row,mac)["fields"]}
                continue
            if mac is not None and mac==normalized:
                if serial and row.get("connectedDeviceSerial") not in (None,"",serial):
                    return {**result,"status":"scoped_lookup_device_conflict"}
                matches.append(observed_client(row,normalized)["fields"])
        if len(matches)>1:return {**result,"status":"scoped_lookup_ambiguous"}
        next_cursor=payload.get("next")
        if next_cursor in (None,""):
            if choose is not None:
                choices=[v for k,v in sorted(candidates.items()) if k not in duplicate]
                result["selectable_clients"]=len(choices)
                if not choices:return {**result,"status":"scoped_no_selectable_clients"}
                selected=choose(tuple({"mac":v["mac"],"name":v["name"]} for v in choices))
                if type(selected) is not int or not 0<=selected<len(choices):
                    return {**result,"status":"scoped_selection_cancelled"}
                chosen=choices[selected]
                return {**result,"status":"exact_client_observed","fields":chosen["fields"],"selected_mac":chosen["mac"]}
            if len(matches)==1:return {**result,"status":"exact_client_observed","fields":matches[0]}
            return {**result,"status":"scoped_client_not_observed"}
        if type(next_cursor) not in (str,int) or not str(next_cursor).isascii() or not str(next_cursor).isdigit() or int(next_cursor)<=int(cursor) or str(next_cursor) in seen:return result
        seen.add(cursor);cursor=str(next_cursor)
    # A positive observation is useful but cannot establish uniqueness on
    # unreviewed pages. Never select a potentially ambiguous record.
    return {**result,"status":"scoped_lookup_page_limit"}


def device_context(bundle,current,serial):
    if not serial:return None
    def matches(entries):
        return [(p,str(s["id"])) for p,e in entries.items() for s in e["scopes"]
                if s["kind"]=="device" and health_serial(s.get("metadata"))==serial]
    saved,live=matches(bundle["results"]),matches(current)
    if len(saved)!=1 or saved!=live:return None
    p,s=saved[0]
    return {"persona":p,"scope":s}

def policy_attribute_evidence(bundle,role,vlan):
    """Account for captured policy coverage separately from literal matching.

    Observed output attributes do not establish evaluation or policy selection.
    """
    from .nac_role_review import explicit_role_attribute
    review=policy_review(bundle)
    rows=[]
    counts={"policies":len(review["policies"]),"occurrences":0,"qualified_occurrences":0,
            "unqualified_occurrences":0,"role_attribute_occurrences":0,"vlan_attribute_occurrences":0,
            "policies_without_rule_list":0,"partial_attribute_occurrences":0,"partial_literal_matches":0}
    for p in review["policies"]:
        if not p["rules_observed"]:counts["policies_without_rule_list"]+=1
        groups=[(None,p["default_attributes"],p["default_gaps"],None)]
        groups.extend((r["captured_index"],r.get("attributes",[]) if r["gaps"] else r["combined_candidate_attributes"],r["gaps"],r["enabled"]) for r in p["rules"])
        for occurrence,attrs,gaps,enabled in groups:
            counts["occurrences"]+=1
            if gaps:
                counts["unqualified_occurrences"]+=1
                counts["partial_attribute_occurrences"]+=bool(attrs)
            else:
                counts["qualified_occurrences"]+=1
            roles={a["value"] for a in attrs if explicit_role_attribute(a)}
            vlans={a["value"] for a in attrs if a["kind"]=="defined-attr" and a["name"]=="ATTR_VLAN_ID"
                   and isinstance(a["value"],str) and parse_reference_ids(a["value"])=={a["value"]}}
            # Keep fully qualified counts distinct from partial observations.
            if not gaps:
                counts["role_attribute_occurrences"]+=bool(roles)
                counts["vlan_attribute_occurrences"]+=bool(vlans)
            role_match=bool(role and roles=={role})
            vlan_match=bool(vlan and vlans=={vlan})
            if role_match or vlan_match:
                counts["partial_literal_matches"]+=bool(gaps)
                rows.append({"policy_id":p["id"],"rule_index":occurrence,
                    "role_matches":role_match,"vlan_matches":vlan_match,"policy_enabled":p["enabled"],"rule_enabled":enabled,
                    "enforcement_qualified":not gaps})
    state=("no_observed_client_attributes" if not role and not vlan else
           "literal_candidates_observed" if any(r["enforcement_qualified"] for r in rows) else
           "partial_literal_candidates_observed" if rows else
           "policy_capture_unqualified" if not review["policy_count_confirmed"] else
           "enforcement_coverage_incomplete" if counts["unqualified_occurrences"] or counts["policies_without_rule_list"] else
           "no_literal_candidate_in_captured_attributes")
    return {"status":state,"capture_status":review["policy_capture_status"],
            "policy_count_confirmed":review["policy_count_confirmed"],"counts":counts,
            "candidates":rows,"authorization_decision_verified":False}


def matching_policy_attributes(bundle,role,vlan):
    return policy_attribute_evidence(bundle,role,vlan)["candidates"]


def correlated_client_site(bundle,current,context):
    """Use explicit stable device siteId, not a guessed configuration scope ID."""
    if not context:return None
    from .targeted_device_review import target_scope
    persona,sid=context["persona"],context["scope"]
    try:
        old,old_serial=target_scope(bundle["results"],persona,sid)
        new,new_serial=target_scope(current,persona,sid)
    except (ValueError,KeyError,TypeError):
        return None
    if old_serial!=new_serial:return None
    def site_id(device,entries):
        value=(device.get("metadata") or {}).get("siteId")
        if type(value) not in (int,str) or not str(value).isascii() or not str(value).isdigit():return None
        # Require a unique observed site entity, distinct from configuration scope.
        matches=[s for s in entries[persona]["scopes"] if s["kind"]=="site"
                 and str((s.get("metadata") or {}).get("id",""))==str(value)]
        return str(value) if len(matches)==1 else None
    a,b=site_id(old,bundle["results"]),site_id(new,current)
    return a if a is not None and a==b else None


def client_events(client,mac,site,connection,hours,*,now=None,probe_extra=False):
    if normalized_mac(mac) is None or not isinstance(site,str) or not site.isascii() or not site.isdigit() or connection not in ("Wired","Wireless") or type(hours) is not int or not 1<=hours<=24:
        raise ValueError("Choose one site and wired/wireless client, up to 24 hours")
    clock=now or datetime.now(timezone.utc)
    if clock.tzinfo is None or clock.utcoffset() is None:raise ValueError("Event clock must be timezone aware")
    end=clock.astimezone(timezone.utc)-timedelta(seconds=1)
    end=end.replace(microsecond=end.microsecond//1000*1000)
    start=end-timedelta(hours=hours)
    fmt=lambda d:d.isoformat(timespec="milliseconds").replace("+00:00","Z")
    params={"context-type":"WIRED_CLIENT" if connection=="Wired" else "WIRELESS_CLIENT",
            "context-identifier":mac,"site-id":site,"start-at":fmt(start),
            "end-at":fmt(end),"limit":100,"sort":"timeAt desc"}
    result={"status":"unqualified","window_hours":hours,"complete":False,"rows":[]}
    try:payload=client.get("/network-troubleshooting/v1/events",**params)
    except APIError as exc:
        if exc.status in (401,429):raise
        return {**result,"status":"request_rejected","http_error":exc.status}
    shape={"object":isinstance(payload,dict),"list_field":"unqualified",
           "row_count":0,"object_rows":0,"event_id_rows":0,"distinct_event_ids":0,
           "timestamp_rows":0,"category_rows":0,"cursor_state":"not_observed"}
    result["response_shape"]=shape
    if not isinstance(payload,dict):return result
    keys=[k for k in ("items","events") if k in payload]
    cursor=payload.get("next")
    if cursor is not None and cursor!="":
        shape["cursor_state"]="present" if type(cursor) in (str,int) else "unqualified"
    if len(keys)!=1:return result
    shape["list_field"]=keys[0]
    if not isinstance(payload[keys[0]],list):return result
    raw=payload[keys[0]]
    shape["row_count"]=len(raw)
    shape["object_rows"]=sum(isinstance(row,dict) for row in raw)
    if len(raw)>100 or shape["object_rows"]!=len(raw):return result
    # The request is client scoped; the response does not establish exact
    # event attribution. Retain only fixed scalar metadata, not descriptions.
    ids=[row["eventId"] for row in raw if type(row.get("eventId")) in (str,int) and row["eventId"]!=""]
    shape["event_id_rows"]=len(ids)
    shape["distinct_event_ids"]=len(set(ids))
    shape["timestamp_rows"]=sum(isinstance(row.get("timeAt"),str) and bool(row["timeAt"]) for row in raw)
    shape["category_rows"]=sum(isinstance(row.get("category"),str) and bool(row["category"]) for row in raw)
    # eventId is a type code, not a unique event identifier.
    identifiers=[row["eventIdentifier"] for row in raw if isinstance(row.get("eventIdentifier"),str) and row["eventIdentifier"]]
    shape["event_identifier_rows"]=len(identifiers)
    shape["distinct_event_identifiers"]=len(set(identifiers))
    normalized=normalized_mac(mac)
    returned=[normalized_mac(row.get("clientMacAddress")) for row in raw]
    shape["client_mac_match_rows"]=sum(value==normalized for value in returned)
    shape["client_mac_conflict_rows"]=sum(value is not None and value!=normalized for value in returned)
    if probe_extra:
        from .client_event_attributes import extra_attribute_probe
        result["extra_attributes"]=extra_attribute_probe(client,raw,mac,site,window=(start,end))
    rows=[{k:row[k] for k in EVENT_FIELDS if type(row.get(k)) in (str,int)} for row in raw]
    return {**result,"status":"client_scoped_request_observations","rows":rows,
            "cursor_present":shape["cursor_state"]=="present","response_event_identity_verified":False}

def fresh_client_context(client,bundle,current,context,fields,vid,*,budget=100):
    from .central_tool import CONFIG_MODULES
    from .targeted_device_review import targeted_review
    persona,scope=context["persona"],context["scope"]
    choices=["roles","layer2-vlan","ethernet-interfaces","portchannels","aaa-profile"] if fields.get("clientConnectionType")=="Wired" else ["roles","wlan-ssids","named-vlan"]
    modules=[m for m in choices if m in CONFIG_MODULES and persona in CONFIG_MODULES[m][1]]
    if not modules:return {"status":"no_applicable_adapter","authorization_decision_verified":False}
    refresh=targeted_review(client,bundle,persona,scope,modules,budget=budget,discover=lambda *_:current)
    by_module={r["module"]:r["effective"] for r in refresh["records"]}
    def exact(module,identity):
        if not identity:return {"state":"selector_not_observed"}
        view=by_module.get(module,{})
        if view.get("after_status")!="list_parsed":return {"identity":identity,"state":"unqualified"}
        profile=view["fresh_profiles"].get(identity)
        if isinstance(profile,dict):return {"identity":identity,"state":"definition_observed","body":profile}
        return {"identity":identity,"state":"count_confirmed_absence" if view["count_confirmed"] else "unqualified"}
    return {"status":"fresh_effective_context_collected","role":exact("roles",fields.get("role")),
            "vlan":exact("layer2-vlan",vid),"port":exact("ethernet-interfaces",fields.get("port")),
            "wlan":exact("wlan-ssids",fields.get("wlanName")),"refresh":refresh,
            "authorization_decision_verified":False}

def investigate_client(client,bundle,mac,*,site=None,hours=4,discover=qualified_scopes,fresh_config=False,lookup_scope=None,choose_client=None,auto_events=False,probe_selected_detail=False):
    if probe_selected_detail and (choose_client is None or fresh_config or auto_events or site is not None):
        raise ValueError("Selected detail qualification requires picker-only mode")
    normalized=normalized_mac(mac)
    if choose_client is None and normalized is None:raise ValueError("Enter exactly one MAC address")
    if choose_client is not None and (mac is not None or lookup_scope is None):raise ValueError("Picker requires one selected device")
    if client.base!=bundle["region"]:raise ValueError("Region mismatch")
    selector=":".join(normalized[i:i+2] for i in range(0,12,2)) if normalized else None
    current=discover(client,bundle)
    report={"schema":1,"kind":"private_client_authorization_review","mac":selector,
            "captured_at":datetime.now(timezone.utc).isoformat(),"configuration_capture_time":bundle.get("captured_at"),
            "central_mutations":0,"authorization_decision_verified":False,"same_tenant_authoritative":False}
    if choose_client is not None:
        from .targeted_device_review import target_scope
        persona,sid=lookup_scope
        _,saved_serial=target_scope(bundle["results"],persona,sid)
        _,live_serial=target_scope(current,persona,sid)
        if saved_serial!=live_serial:raise ValueError("Lookup device identity changed")
        selected=scoped_client_lookup(client,None,serial=live_serial,choose=choose_client)
        report["scoped_lookup"]={k:v for k,v in selected.items() if k not in ("fields","selected_mac")}
        report["monitoring"]={"status":selected["status"],"fields":selected["fields"],"source":"scoped_list","attempts":[]}
        if selected["status"]!="exact_client_observed":
            return report
        normalized=selected["selected_mac"]
        selector=":".join(normalized[i:i+2] for i in range(0,12,2))
        report["mac"]=selector
        if probe_selected_detail:
            detail=read_client_details(client,normalized)
            report["selected_detail"]=detail
            listed=report["monitoring"]["fields"]
            returned=detail["fields"]
            shared=sorted(set(listed)&set(returned))
            report["detail_comparison"]={"shared_fields":len(shared),
                "matching_fields":sum(listed[k]==returned[k] for k in shared),
                "different_fields":sum(listed[k]!=returned[k] for k in shared),
                "device_identity_matches":returned.get("connectedDeviceSerial")==live_serial}
            return report
    else:
        report["monitoring"]=read_client_details(client,normalized)
    # Preserve the primary not-found evidence if the alternate encoding
    # is rejected as malformed. Never bypass a later permission, throttling
    # or service failure.
    monitoring=report["monitoring"]
    selector_rejections=[a["http_status"] for a in monitoring.get("attempts",[])]
    fallback_allowed=(monitoring["status"]=="request_rejected"
                      and monitoring.get("http_error") in (400,404)
                      and 404 in selector_rejections
                      and all(status in (400,404) for status in selector_rejections))
    if lookup_scope is not None and choose_client is None:
        report["scoped_lookup"]={"status":"not_needed" if monitoring["status"]=="exact_client_observed" else "detail_failure_not_eligible"}
    if lookup_scope is not None and choose_client is None and fallback_allowed:
        persona,sid=lookup_scope
        from .targeted_device_review import target_scope
        _,saved_serial=target_scope(bundle["results"],persona,sid)
        _,live_serial=target_scope(current,persona,sid)
        if saved_serial!=live_serial:raise ValueError("Lookup device identity changed")
        fallback=scoped_client_lookup(client,normalized,serial=live_serial)
        report["scoped_lookup"]={k:v for k,v in fallback.items() if k!="fields"}
        if fallback["status"]=="exact_client_observed":
            report["monitoring"]={**report["monitoring"],"status":"exact_client_observed","fields":fallback["fields"],"source":"scoped_list"}
    fields=report["monitoring"]["fields"]
    context=device_context(bundle,current,fields.get("connectedDeviceSerial"))
    registrations=nac_review(bundle)
    report["registrations"]=[{k:row[k] for k in ("id","enabled","tags_observed","references")} for row in registrations["rows"] if row["mac"]==normalized]
    report["registration_count_confirmed"]=registrations["count_confirmed"]
    report["captured_device_context"]=context
    role=fields.get("role")
    raw=fields.get("vlanId")
    vid=str(raw) if type(raw) in (str,int) and parse_reference_ids(raw)=={str(raw)} else None
    report["captured_visibility"]={}
    if context:
        index=DestinationEvidence(bundle)
        for module,identity in (("roles",role),("layer2-vlan",vid)):
            if identity:
                evidence=index.target(context["persona"],context["scope"],module,identity)
                report["captured_visibility"][module]={"identity":identity,"state":evidence["state"]}
    policy=policy_attribute_evidence(bundle,role,vid)
    report["matching_policy_attributes"]=policy.pop("candidates")
    report["policy_attribute_evidence"]=policy
    report["fresh_device_context"]={"status":"not_requested"}
    if fresh_config:
        report["fresh_device_context"]=fresh_client_context(client,bundle,current,context,fields,vid) if context else {"status":"device_identity_unqualified"}
    report["events"]={"status":"not_requested","complete":False,"rows":[]}
    if auto_events or site is not None:
        if auto_events and site is not None:raise ValueError("Choose automatic or explicit site selection")
        verified_site=correlated_client_site(bundle,current,context)
        # Both modes use the monitoring site entity, not a configuration scope.
        if verified_site is None or (not auto_events and site!=verified_site):
            report["events"]={"status":"site_identity_unqualified","complete":False,"rows":[]}
            site=None
        else:
            site=verified_site
    if site is not None:
        if fields.get("clientConnectionType") in ("Wired","Wireless"):
            try:report["events"]=client_events(client,selector,site,fields["clientConnectionType"],hours,probe_extra=auto_events)
            except APIError as exc:report["events"]={"status":"request_rejected","http_error":exc.status,"rows":[],"complete":False}
            except (RuntimeError,OSError,ValueError):report["events"]={"status":"read_failed","rows":[],"complete":False}
        else:report["events"]={"status":"client_connection_type_unqualified","complete":False,"rows":[]}
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--mac",help="One client; if omitted, prompt locally")
    parser.add_argument("--site",help="Optional verified monitoring site entity ID for client-scoped recent events")
    parser.add_argument("--hours",type=int,choices=range(1,25),default=4)
    parser.add_argument("--fresh-config",action="store_true",help="Refresh the observed connected device context")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new private output")
    from .config_app import Workspace,audit_files
    from .review_dispositions import snapshot_binding
    client=None
    try:
        files=audit_files(args.directory)
        if not files:raise ValueError("No saved capture")
        w=Workspace(args.directory);name=args.snapshot or files[0].name
        bundle=w.reviewed_snapshot(name);binding=snapshot_binding(w,name,bundle)
        mac=args.mac or getpass.getpass("Client MAC address: ")
        if normalized_mac(mac) is None:raise ValueError("Invalid MAC")
        token=os.getenv("CENTRAL_ACCESS_TOKEN")
        client_id=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client=Central(bundle["region"],token,client_id,secret)
        report=investigate_client(client,bundle,mac,site=args.site,hours=args.hours,fresh_config=args.fresh_config)
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Saved capture changed")
        write_private(args.output,report)
        print("Private client authorization evidence saved; no policy selection or authorization decision inferred.")
        return 0 if report["monitoring"]["status"]=="exact_client_observed" else 1
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        parser.exit(1,"Client review blocked; check captured context and Central access.\n")
    finally:
        if client is not None:client.client_id=client.client_secret=client.token=None

if __name__=="__main__":
    raise SystemExit(main())
