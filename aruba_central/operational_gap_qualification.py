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
