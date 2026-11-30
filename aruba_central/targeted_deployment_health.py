"""Targeted read of the existing Central configuration-health active issue contract."""
from .central_tool import ALPHA,APIError,health_serial,canonical

def active_issue_review(client,bundle,metadata):
    serial=health_serial(metadata)
    if not serial:raise ValueError("Device serial unqualified")
    prior=(bundle.get("configuration_health") or {}).get("active_issues",{}).get(serial,{})
    result={"status":"unqualified","prior_status":prior.get("status","not_collected"),
            "response_identity_verified":False,"request_device_scoped":True,"deployment_verified":False,"comparison":"unqualified"}
    try:payload=client.get(ALPHA+"/config-health/active-issue",serial=serial)
    except APIError as exc:
        if exc.status in (401,429):raise
        return {**result,"status":"request_rejected","http_error":exc.status}
    except (RuntimeError,OSError,ValueError):
        return {**result,"status":"read_failed"}
    if not isinstance(payload,dict):return result
    identity=health_serial(payload)
    identity_fields=any(k in payload for k in ("serial","serialNumber"))
    if identity_fields and identity!=serial:return {**result,"status":"response_identity_conflict"}
    result.update(status="response_received",response_identity_verified=identity==serial,raw=payload,
                  identity_evidence="explicit_response_identity" if identity==serial else "request_scope_only")
    if prior.get("status")=="response_received" and isinstance(prior.get("raw"),dict):
        before_identity=health_serial(prior["raw"])
        if before_identity==identity==serial:
            result["comparison"]="literal_response_unchanged" if canonical(prior["raw"])==canonical(payload) else "literal_response_changed"
    return result
