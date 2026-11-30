"""Offline subscription evidence from captured device inventory.

Inventory tier is an observation at capture time, not a live entitlement check.
Never expose subscription keys or assume a missing tier means Foundation.
"""
from collections import Counter,defaultdict
from .central_tool import health_serial

TIER_LABELS={"advanced":"Advanced reported","foundation":"Foundation reported",
             "other":"Other tier reported","not_reported":"Tier not reported",
             "inventory_missing":"Inventory identity missing","inventory_ambiguous":"Inventory identity ambiguous"}

# Exact observed product-specific identifiers. Unknown products remain unclassified.
TIER_ALIASES={"foundation":"foundation","advanced":"advanced",
              "foundation_switch_6100":"foundation"}

def normalize_tier(value):
    if value is None or value=="":return "not_reported"
    return TIER_ALIASES.get(value.strip().casefold(),"other") if isinstance(value,str) else "other"

def tier_index(bundle):
    by_serial=defaultdict(list)
    for record in bundle.get("inventory",[]):
        if not isinstance(record,dict):continue
        row=record.get("inventory")
        serial=health_serial(row)
        if serial:by_serial[serial].append(row)
    result={}
    for serial,rows in by_serial.items():
        if len(rows)!=1:
            result[serial]="inventory_ambiguous";continue
        result[serial]=normalize_tier(rows[0].get("tier"))
    return result

def captured_tier(index,metadata):
    return index.get(health_serial(metadata),"inventory_missing")

def stream_eligibility(bundle,choices):
    index=tier_index(bundle)
    counts=Counter(index.get(serial,"inventory_missing") for _,_,serial,_,_ in choices)
    return {"schema":1,"kind":"anonymous_switch_stream_eligibility","captured_switches":len(choices),
            "tier_observations":dict(counts),"logical_get_attempts":0,"stream_connections":0,
            "central_mutations":0,"live_entitlement_verified":False,"safe_to_apply":False}
