"""Track one exact captured profile through a bounded history."""
from datetime import datetime
from collections import Counter
from .central_tool import canonical,field_differences
from .remediation_review import comparable,same_device,scope_meta,captured_observation

def profile_timeline(anchor_name,anchor,captures,persona,scope,module,identity,*,confirmed=False):
    if not confirmed:raise ValueError("Confirm the captures belong to the same tenant")
    if persona!="Library" and not scope:raise ValueError("Choose exact captured scope")
    if persona=="Library" and scope:raise ValueError("Library has no scope")
    def timestamp(bundle):
        try:
            t=datetime.fromisoformat(bundle["captured_at"])
            return t if t.tzinfo else None
        except (TypeError,ValueError,KeyError):return None
    latest=timestamp(anchor)
    if latest is None or anchor.get("collection_checkpoint",{}).get("mixed_capture_times"):
        raise ValueError("Choose a fresh timestamped anchor capture")
    result=[]
    for name,bundle in captures:
        t=timestamp(bundle)
        row={"snapshot":name,"captured_at":bundle.get("captured_at"),"state":"unqualified","observation":None}
        try:
            if t is None:raise ValueError("Timestamp unavailable")
            if name==anchor_name:
                if t!=latest:raise ValueError("Anchor changed")
            else:
                comparable(bundle,anchor,confirmed)
            if persona!="Library":
                a,b=scope_meta(anchor,persona,scope),scope_meta(bundle,persona,scope)
                if not a or not b or a["kind"]!=b["kind"]:raise ValueError("Scope identity unverified")
                if a["kind"]=="device" and not same_device(bundle,anchor,persona,scope):
                    raise ValueError("Device identity unverified")
            row["observation"]=captured_observation(bundle,persona,module,scope,"library" if persona=="Library" else "effective",identity)
            row["state"]=row["observation"]["state"]
        except ValueError as exc:
            row["reason"]=str(exc)
        result.append((t,row))
    result.sort(key=lambda pair:(pair[0] is not None,pair[0] or latest,pair[1]["snapshot"]))
    rows=[];previous=None
    timestamps=Counter(t for t,_ in result if t is not None)
    for t,row in result:
        observation=row["observation"]
        row["transition"]="no_previous_qualified_observation"
        row["differences"]=[]
        if t is not None and timestamps[t]>1:
            row["transition"]="capture_order_unverified"
            previous=None
            rows.append(row)
            continue
        if previous is not None and observation is not None and previous["state"] in ("present","absent") and observation["state"] in ("present","absent"):
            if previous["state"]!=observation["state"]:
                row["transition"]="observed_presence_change"
            elif canonical(previous)!=canonical(observation):
                row["transition"]="observed_evidence_change"
                if observation["state"]=="present":
                    row["differences"]=field_differences(previous["body"],observation["body"])
            else:row["transition"]="same_observed_evidence"
        previous=observation
        rows.append(row)
    return {"rows":rows,"same_tenant_verified":False,"complete":False,"safe_to_apply":False}
