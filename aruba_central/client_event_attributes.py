"""Bounded event-detail qualification, never raw attribute export.

Documented contracts:
https://developer.arubanetworks.com/new-central/reference/eventlistv1
https://developer.arubanetworks.com/new-central/reference/eventextraattributesv1
Vendor MRT collection distinguishes eventId (event type) from eventIdentifier
(unique event) and documents eventExtraAttributes as label/value rows.
"""
import re
from collections import Counter
from datetime import datetime
from .central_tool import APIError
from .nac_review import normalized_mac

def event_selectors(rows,mac,*,window=None):
    """Select only unique exact-client events within the requested time window."""
    normalized=normalized_mac(mac)
    if normalized is None:raise ValueError("Invalid selected client")
    identifiers=Counter(row.get("eventIdentifier") for row in rows
                        if isinstance(row.get("eventIdentifier"),str))
    result=[]
    for row in rows:
        ident,stamp=row.get("eventIdentifier"),row.get("timeAt")
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",ident) or ident in (".","..") or identifiers[ident]!=1:continue
        if normalized_mac(row.get("clientMacAddress"))!=normalized:continue
        if not isinstance(stamp,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z",stamp):continue
        try:instant=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        except ValueError:continue
        if window is not None and not window[0]<=instant<=window[1]:continue
        result.append((ident,stamp))
    return result

def extra_attribute_probe(client,rows,mac,site,*,window=None):
    if not isinstance(site,str) or not site.isascii() or not site.isdigit():raise ValueError("Invalid site")
    selectors=event_selectors(rows,mac,window=window)
    summary={"eligible_events":len(selectors),"attempts":0,"response_objects":0,
             "qualified_envelopes":0,"attribute_rows":0,"label_value_rows":0,
             "http_status_counts":{},"read_failures":0,
             "response_event_identity_verified":False,"authorization_decision_verified":False}
    statuses=Counter()
    for ident,stamp in selectors[:3]:
        summary["attempts"]+=1
        try:payload=client.get("/network-troubleshooting/v1/event-extra-attributes",
                              **{"event-identifier":ident,"site-id":site,"time-at":stamp})
        except APIError as exc:
            if type(exc.status) is int and 100<=exc.status<=599:statuses[str(exc.status)]+=1
            if exc.status in (401,403,429):break
            continue
        except (RuntimeError,OSError,ValueError):
            summary["read_failures"]+=1
            break
        if not isinstance(payload,dict):continue
        summary["response_objects"]+=1
        values=payload.get("eventExtraAttributes")
        if not isinstance(values,list) or len(values)>1000:continue
        summary["attribute_rows"]+=len(values)
        valid=sum(isinstance(row,dict) and isinstance(row.get("label"),str)
                  and type(row.get("value")) in (str,int,float,bool) for row in values)
        summary["label_value_rows"]+=valid
        if valid==len(values):summary["qualified_envelopes"]+=1
    summary["http_status_counts"]=dict(statuses)
    return summary
