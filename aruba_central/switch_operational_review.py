"""Targeted New Central switch monitoring, without claiming forwarding.

https://developer.arubanetworks.com/new-central/reference/listinterfacesv1
https://developer.arubanetworks.com/new-central/reference/getlagsummaryv1
"""
from urllib.parse import quote
from .central_tool import APIError,health_serial

FIELDS=("name","port","status","operStatus","adminStatus","speed","duplex","lag","nativeVlan","vlanMode","poeStatus","poeClass","alias","mtu","ipv4","neighbourFamily","neighbourRole","connector","members","ports","count","id","serialNumber","serial")
def records(payload,expected):
    if not isinstance(payload,dict):return None
    candidates=[payload[k] for k in expected if k in payload]
    if len(candidates)!=1 or not isinstance(candidates[0],list) or any(not isinstance(row,dict) for row in candidates[0]):return None
    return candidates[0]

def lag_summary(lag_payload, *, serial=None):
    lags=records(lag_payload,("lags","items","lag"))
    lag={"state":"schema_unqualified","rows":[],"count_confirmed":False,
         "returned_count_state":"not_observed"}
    # A stack/conductor response may use different identity semantics. Never
    # correlate explicitly contradictory or malformed identity to this selector.
    if (serial is not None and isinstance(lag_payload,dict)
            and any(k in lag_payload for k in ("serial","serialNumber"))
            and health_serial(lag_payload)!=serial):
        lag["state"]="response_identity_conflict"
        return lag
    if lags is not None:
        lag.update(state="observed_count_unqualified",
                   rows=[{k:row[k] for k in FIELDS if k in row} for row in lags])
        names=[row.get("name") for row in lags]
        unique=all(isinstance(n,str) and n.strip() for n in names) and len(names)==len(set(names))
        if "count" in lag_payload:
            count=lag_payload["count"]
            lag["returned_count_state"]=("matches_returned_rows" if type(count) is int and count==len(lags)
                                         else "conflicting_or_invalid")
        if not unique:
            lag["state"]="identity_unqualified"
        elif lag["returned_count_state"]=="conflicting_or_invalid":
            lag["state"]="count_conflict"
        elif "total" in lag_payload:
            total=lag_payload["total"]
            if type(total) is int and total==len(lags):
                lag.update(state="observed",count_confirmed=True)
            else:
                lag["state"]="count_conflict"
    return lag

def offset_matches(value, expected):
    """The published interface response schema permits a string offset.

    Only the canonical decimal representation of the requested offset
    is accepted; never coerce null, boolean, cursor or malformed values.
    """
    return (type(value) is int and value==expected
            or type(value) is str and value==str(expected))


def interface_page_evidence(payload, rows, serial, offset):
    """Allowlisted shape evidence only, even when the page is rejected."""
    from collections import Counter
    result={"requested_offset":offset,"returned_rows":len(rows) if rows is not None else None,
            "object":isinstance(payload,dict),"fields":{},"row_identity":{}}
    if not isinstance(payload,dict):
        return result
    for key in ("count","total","offset"):
        if key not in payload:
            continue
        value=payload[key]
        kind=("integer" if type(value) is int else "boolean" if type(value) is bool
              else "null" if value is None else "decimal_string"
              if type(value) is str and value.isascii() and value.isdecimal()
              else "empty_string" if value=="" else "nondecimal_string" if type(value) is str
              else "other")
        field={"kind":kind,"integer_value":value if type(value) is int and value>=0 else None}
        if key=="offset":
            field["matches_requested_offset"]=offset_matches(value,offset)
        elif rows is not None:
            field["matches_returned_rows"]=type(value) is int and value==len(rows)
        result["fields"][key]=field
    counts=Counter()
    for row in rows or []:
        if not any(k in row for k in ("serial","serialNumber")):
            counts["absent"]+=1
        else:
            identity=health_serial(row)
            counts["matches_selector" if identity==serial else "other_serial" if identity else "malformed_or_conflicting"]+=1
    result["row_identity"]=dict(counts)
    return result


def interface_summary(read,serial,*,max_pages=5,filter_expression=None):
    """Reuse identical page and identity validation for unfiltered/filtered reads."""
    if type(max_pages) is not int or not 1<=max_pages<=20:
        raise ValueError("Invalid interface page budget")
    extra={"filter":filter_expression} if filter_expression is not None else {}
    interface={"state":"unqualified","rows":[],"count_confirmed":False,"pages":0,
               "returned_count_state":"not_observed"}
    interface["page_evidence"]=[]
    interface["terminal_count_reconciled"]=False
    interface["response_offset_state"]="not_observed"
    seen=set();total=None
    for page in range(max_pages):
        payload=read("/interfaces",limit=200,offset=len(interface["rows"]),**extra)
        rows=records(payload,("interfaces","items"))
        interface["page_evidence"].append(interface_page_evidence(payload,rows,serial,len(seen)))
        if rows is None or len(rows)>200:
            if interface["rows"]:interface["state"]="partial_observation"
            break
        interface["pages"]+=1
        if (any(k in payload for k in ("serial","serialNumber"))
                and health_serial(payload)!=serial):
            interface["state"]="response_identity_conflict";break
        names=[row.get("name") for row in rows]
        if any(not isinstance(n,str) or not n.strip() for n in names) or len(set(names))!=len(names) or seen.intersection(names):
            interface["state"]="ambiguous_identity";break
        if "count" in payload:
            if type(payload["count"]) is not int or payload["count"]!=len(rows):
                interface.update(state="count_conflict",returned_count_state="conflicting_or_invalid");break
            interface["returned_count_state"]="matches_returned_rows"
        n=payload.get("total")
        if "total" in payload and (type(n) is not int or n<0 or total is not None and total!=n):
            interface["state"]="count_conflict";break
        if n is not None:total=n
        if total is not None and len(seen)+len(rows)>total:
            interface["state"]="count_conflict";break
        if "offset" in payload:
            if offset_matches(payload["offset"],len(seen)):
                interface["response_offset_state"]="matches_requested_offset"
            else:
                value=payload["offset"]
                # The interface API documents numeric request offsets but
                # its public response example uses an arbitrary string.
                # Preserve positive identity/count evidence on a single
                # terminal page without treating unknown response metadata
                # as a valid pagination offset or as proof of absence.
                # Numeric contradictions (including noncanonical numeric
                # strings) and subsequent-page conflicts stay rejected.
                import re
                opaque=(value is None or
                        type(value) is str and not re.fullmatch(r"[+-]?[0-9]+",value.strip()))
                if (page==0 and rows and opaque and type(payload.get("count")) is int
                        and payload["count"]==len(rows)==total
                        and all(health_serial(row)==serial for row in rows)):
                    interface.update(state="observed_offset_unqualified",
                                     terminal_count_reconciled=True,
                                     response_offset_state="unqualified",
                                     rows=[{k:row[k] for k in FIELDS if k in row} for row in rows])
                else:
                    interface.update(state="count_conflict",response_offset_state="conflicting_or_invalid")
                break
        seen.update(names)
        interface["rows"].extend({k:row[k] for k in FIELDS if k in row} for row in rows)
        if total is not None and len(seen)==total:
            interface.update(state="observed",count_confirmed=True);break
        if not rows:
            interface["state"]="partial_observation" if total is not None else "observed_count_unqualified";break
        if len(rows)<200 and total is None:
            interface["state"]="observed_count_unqualified";break
        interface["state"]="page_limit_reached"
    return interface


def monitor_switch(client,metadata,*,max_pages=5):
    if type(max_pages) is not int or not 1<=max_pages<=20:raise ValueError("Invalid interface page budget")
    serial=health_serial(metadata)
    if not serial or len(serial)>16:raise ValueError("Switch serial selector unqualified")
    base="/network-monitoring/v1/switches/"+quote(serial,safe="")
    def read(path,**params):
        try:return client.get(base+path,**params)
        except APIError as exc:
            if exc.status in (401,429):raise
            return None
        except (RuntimeError,ValueError,OSError):return None
    interface=interface_summary(read,serial,max_pages=max_pages)
    lag=lag_summary(read("/lag"),serial=serial)
    return {"interfaces":interface,"lags":lag,"selector_identity":serial,"forwarding_verified":False,"response_device_identity_verified":False}

def correlate_switch(records,monitoring):
    config={}
    for record in records:
        if record["module"] not in ("ethernet-interfaces","portchannels"):continue
        for identity,body in record["effective"]["fresh_profiles"].items():
            config.setdefault(identity,[]).append({"module":record["module"],"body":body})
    rows=[]
    for observed in monitoring["interfaces"]["rows"]:
        name=observed["name"]
        matched=config.get(name,[])
        rows.append({"interface":name,"monitoring":observed,"configuration":matched,
                    "state":"exact_literal_identity" if len(matched)==1 else "ambiguous_identity" if matched else "configuration_unqualified"})
    return rows
