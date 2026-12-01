"""Focused G09 evidence: only LAG and active issue reads for one selected switch.

Report fixed structural categories, never private selector or response values.
Declared counts are observations, not proof of completeness or deployment.
"""
from urllib.parse import quote
from .central_tool import ALPHA, APIError, health_serial
from .switch_operational_review import lag_summary
from .targeted_deployment_health import active_issue_review
from .targeted_device_review import target_scope


def envelope_shape(payload, serial, *, list_fields):
    result={"object":isinstance(payload,dict),"identity_field_count":0,
            "identity_state":"not_observed","lists":{},"other_list_fields":0,
            "count_fields":{},"metadata_object":False}
    if not isinstance(payload,dict):
        return result
    identities=[payload[k] for k in ("serial","serialNumber") if k in payload]
    result["identity_field_count"]=len(identities)
    if identities:
        result["identity_state"]=("matches_selected_serial" if all(type(v) is str and v==serial for v in identities)
                                  else "identity_unqualified")
    for field in list_fields:
        if field in payload:
            values=payload[field]
            result["lists"][field]={"list":isinstance(values,list),
                "rows":len(values) if isinstance(values,list) else None,
                "object_rows":sum(isinstance(row,dict) for row in values) if isinstance(values,list) else None}
    result["other_list_fields"]=sum(isinstance(v,list) for k,v in payload.items() if k not in list_fields)
    meta=payload.get("metadata")
    result["metadata_object"]=isinstance(meta,dict)
    for label,source in (("top",payload),("metadata",meta)):
        if not isinstance(source,dict):
            continue
        for field in ("total","count","offset"):
            if field in source:
                value=source[field]
                result["count_fields"][label+"."+field]={"valid_integer":type(value) is int and value>=0,
                    "value":value if type(value) is int and value>=0 else None}
    return result


def operational_gap_probe(client,bundle,current,persona,scope):
    from .central_tool import PERSONAS
    if persona not in PERSONAS or client.base!=bundle["region"]:
        raise ValueError("Selected switch context unqualified")
    _,serial=target_scope(bundle["results"],persona,scope)
    fresh_scope,fresh_serial=target_scope(current,persona,scope)
    if serial!=fresh_serial or len(serial)>16:
        raise ValueError("Selected switch identity changed or selector unqualified")
    lag_fields=("lags","items","lag")
    # The published configuration-health example includes separate issue lists.
    issue_fields=("issues","activeIssues","active-issue","active-issues","items",
                  "configPullFailures","configPushFailures","invalidConfig","filteredConfig")
    lag={"status":"read_failed"}
    try:
        payload=client.get("/network-monitoring/v1/switches/"+quote(serial,safe="")+"/lag")
        observation=lag_summary(payload,serial=serial)
        lag={"status":"response_received","state":observation["state"],
             "count_confirmed":observation["count_confirmed"],"returned_count_state":observation["returned_count_state"],"rows":len(observation["rows"]),
             "shape":envelope_shape(payload,serial,list_fields=lag_fields)}
    except APIError as exc:
        if exc.status in (401,429):
            raise
        lag={"status":"request_rejected","http_status":exc.status}
    except (RuntimeError,OSError,ValueError):
        pass
    previous=(bundle.get("configuration_health") or {}).get("active_issues",{}).get(serial,{})
    # Existing read-only adapter preserves exact positive response identity.
    health=active_issue_review(client,bundle,fresh_scope.get("metadata") or {})
    return {"status":"observations_collected","lags":lag,
            "deployment_health":{"status":health["status"],"http_status":health.get("http_error"),
                 "response_identity_verified":health["response_identity_verified"],"comparison":health["comparison"],
                 "saved_shape":envelope_shape(previous.get("raw"),serial,list_fields=issue_fields),
                 "fresh_shape":envelope_shape(health.get("raw"),serial,list_fields=issue_fields)},
            "response_device_identity_authoritative":False,"forwarding_verified":False,
            "deployment_verified":False,"safe_to_apply":False}

def lag_membership_corroboration(client, metadata, *, max_lags=8, max_pages=5):
    """Compare explicit LAG labels using independently filtered interface reads.

    https://developer.arubanetworks.com/new-central/reference/listinterfacesv1
    The documented 'lag eq' filter is used only for a literal LAG identity
    already present in both unfiltered interfaces and the LAG summary.
    Counted member agreement does not prove complete LAG enumeration or
    actual forwarding. No raw labels, port identities or serials are exported.
    """
    from collections import Counter
    from .switch_operational_review import monitor_switch, interface_summary
    if type(max_lags) is not int or not 1 <= max_lags <= 20:
        raise ValueError("Invalid LAG sample bound")
    serial = health_serial(metadata)
    monitoring = monitor_switch(client, metadata, max_pages=max_pages)
    interfaces, lags = monitoring["interfaces"], monitoring["lags"]
    result = {"interface_state": interfaces["state"], "interface_count_confirmed": interfaces["count_confirmed"],
              "interface_rows": len(interfaces["rows"]), "interface_page_evidence":interfaces.get("page_evidence",[]),
              "interface_terminal_count_reconciled":interfaces.get("terminal_count_reconciled",False),
              "interface_response_offset_state":interfaces.get("response_offset_state","not_observed"),
              "lag_state": lags["state"],
              "lag_count_confirmed": lags["count_confirmed"], "lag_rows": len(lags["rows"]),
              "filter_contract": "lag_eq_literal_observation", "observations": [],
              "complete_lag_enumeration_verified": False, "forwarding_verified": False,
              "response_device_identity_authoritative": False, "safe_to_apply": False}
    if lags["state"] not in ("observed","observed_count_unqualified"):
        result["state"] = "baseline_unqualified"
        return result
    by_name = {row["name"]: row for row in lags["rows"]}
    observed = {}
    unknown = Counter()
    for row in interfaces["rows"]:
        value = row.get("lag")
        if isinstance(value,str) and value in by_name:
            observed.setdefault(value,set()).add(row["name"])
        elif "lag" in row:
            unknown["nonmatching_lag_field"] += 1
        else:
            unknown["missing_lag_field"] += 1
    # The published LAG schema uses ports and a per-LAG count. A valid
    # explicit set gives a new filter selector even if the unfiltered
    # interface enumeration was rejected. Do not equate this with baseline
    # or complete LAG enumeration qualification.
    def explicit_ports(row):
        ports=row.get("ports")
        if (not isinstance(ports,list) or not ports
                or any(not isinstance(p,str) or not p.strip() for p in ports)
                or len(set(ports))!=len(ports)
                or type(row.get("count")) is not int or row["count"]!=len(ports)):
            return None
        if "members" in row:
            members=row["members"]
            if (not isinstance(members,list) or any(not isinstance(m,str) for m in members)
                    or len(set(members))!=len(members) or set(members)!=set(ports)):
                return None
        return set(ports)
    summary_sets={name:ports for name,row in by_name.items() if (ports:=explicit_ports(row)) is not None}
    baseline_count_qualified=interfaces["count_confirmed"]
    baseline_positive=baseline_count_qualified or interfaces.get("terminal_count_reconciled",False)
    if not baseline_positive:
        observed={}
    selected=set(observed)|set(summary_sets)
    result["summary_port_sets_count_matched"]=len(summary_sets)
    if not selected and not baseline_count_qualified:
        result["state"]="baseline_unqualified"
        return result
    result["interface_lag_field_observations"] = dict(unknown)
    result["exact_lag_labels_observed"] = len(observed)
    result["summary_labels_without_matching_interface"] = len(set(by_name)-set(observed))
    result["sample_bound_reached"] = len(selected)>max_lags
    base = "/network-monitoring/v1/switches/" + quote(serial,safe="")
    def read(path, **params):
        try:
            return client.get(base+path, **params)
        except APIError as exc:
            if exc.status in (401,429):
                raise
            return None
        except (RuntimeError,OSError,ValueError):
            return None
    for name in sorted(selected)[:max_lags]:
        if any(ord(c)<32 or ord(c)==127 for c in name):
            continue
        expression = "lag eq '" + name.replace("'", "''") + "'"
        if len(expression)>256:
            continue
        filtered = interface_summary(read,serial,max_pages=max_pages,filter_expression=expression)
        expected = observed.get(name)
        summary_ports = summary_sets.get(name)
        rows = filtered["rows"]
        exact = bool(rows) and all(isinstance(row.get("lag"),str) and row["lag"]==name for row in rows)
        names = {row["name"] for row in rows}
        members = by_name[name].get("members")
        member_state = "not_observed" if "members" not in by_name[name] else "shape_unqualified"
        if (isinstance(members,list) and all(isinstance(m,str) and m.strip() for m in members)
                and len(set(members))==len(members)):
            member_state = ("baseline_unqualified" if expected is None else
                            "literal_members_match" if set(members)==expected else "literal_members_differ")
        baseline_agrees=expected is not None and names==expected
        summary_agrees=summary_ports is not None and names==summary_ports
        state="filter_unqualified_or_conflicting"
        if filtered["count_confirmed"] and exact:
            if baseline_count_qualified and baseline_agrees and (summary_ports is None or summary_agrees):
                state="counted_filter_reconciled"
            elif not baseline_positive and expected is None and summary_agrees:
                state="counted_summary_filter_reconciled"
        if (state=="filter_unqualified_or_conflicting" and exact and summary_agrees
                and (filtered["count_confirmed"] or filtered.get("terminal_count_reconciled",False))
                and ((not baseline_positive and expected is None) or baseline_agrees)
                and (filtered.get("terminal_count_reconciled",False)
                     or interfaces.get("terminal_count_reconciled",False))):
            state="observed_port_sets_agree_offset_unqualified"
        result["observations"].append({
            "unfiltered_member_rows":len(expected) if expected is not None else None,
            "filtered_member_rows":len(rows),
            "filtered_count_confirmed":filtered["count_confirmed"], "filtered_state":filtered["state"],
            "filtered_terminal_count_reconciled":filtered.get("terminal_count_reconciled",False),
            "filtered_response_offset_state":filtered.get("response_offset_state","not_observed"),
            "filtered_page_evidence":filtered.get("page_evidence",[]),
            "filtered_labels_match":exact, "exact_interface_identity_set_match":baseline_agrees,
            "summary_member_state":member_state,
            "summary_port_rows":len(summary_ports) if summary_ports is not None else None,
            "exact_summary_port_set_match":summary_agrees,"state":state})
    result["state"] = ("sampled_filters_reconciled" if result["observations"]
                       and len(result["observations"]) == len(selected)
                       and all(row["state"]=="counted_filter_reconciled" for row in result["observations"])
                       else "sampled_summary_filters_reconciled" if result["observations"]
                       and len(result["observations"])==len(selected)
                       and all(row["state"] in ("counted_filter_reconciled","counted_summary_filter_reconciled")
                               for row in result["observations"])
                       else "sampled_port_sets_agree_offset_unqualified" if result["observations"]
                       and len(result["observations"])==len(selected)
                       and all(row["state"] in ("counted_filter_reconciled","counted_summary_filter_reconciled",
                                                "observed_port_sets_agree_offset_unqualified")
                               for row in result["observations"])
                       else "sampled_filters_incomplete_or_unqualified")
    return result

