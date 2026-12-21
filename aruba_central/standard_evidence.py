"""Exact collection/individual contradictions for configuration standards."""
from collections import Counter

from .central_tool import CONFIG_MODULES, canonical, parse_reference_ids, profile_body, scope_id


def collection_count_qualified(view):
    """A positive count flag cannot override incomplete pagination."""
    return (view.get("status") == "list_parsed" and view.get("count_confirmed") is True
            and view.get("pagination_status") in (None, "complete", "pagination_exhausted"))


def conflicting_profiles(bundle,persona,module,scope,view,identities=None,*,side="effective"):
    if view.get("status") != "list_parsed":
        return {}
    reads=(bundle.get("keyed_profile_details") or {}).get("profiles",{}).get(persona,{}).get(str(scope),{}).get(module,{})
    output={}
    for identity, sides in reads.items():
        if identities is not None and identity not in identities:
            continue
        read=sides.get(side,{})
        if read.get("status")!="identity_observed" or not isinstance(read.get("profile"),dict):
            continue
        raw=view.get("profiles",{}).get(identity)
        body=profile_body(read["profile"])
        if isinstance(raw,dict):
            saved=profile_body(raw)
            if canonical(saved)!=canonical(body):
                output[identity]={"collection_state":"present","collection_body":saved,"individual_body":body}
                if module=="server-groups":
                    output[identity]["difference_kind"]=profile_conflict_kind(module,saved,body)
        elif collection_count_qualified(view):
            output[identity]={"collection_state":"count_confirmed_absent","individual_body":body}
    return output

def standard_scope_observations(rows, persona):
    """Select native scope IDs only; keep non-native/ambiguous device rows visible."""
    from .site_comparison import reported_id
    from .switch_replacement import device_functions

    counts = Counter()
    devices = {}
    trusted = {}
    for row in rows:
        native = row.get("id")
        sid = reported_id(native)
        metadata = row.get("metadata") or {}
        aliases = {sid}
        has_scope_metadata = isinstance(metadata, dict) and any(k in metadata for k in ("scopeId", "scopeID"))
        if has_scope_metadata:
            aliases.update(reported_id(metadata.get(k)) for k in ("scopeId", "scopeID"))
        counts.update(aliases - {None})
        if sid is None:
            continue
        if row.get("kind") == "device":
            devices.setdefault(sid, row)
        if type(native) is not str or not isinstance(metadata, dict):
            continue
        if row.get("kind") == "device" and device_functions(metadata) - {persona}:
            continue
        if has_scope_metadata:
            try:
                if scope_id(metadata) != sid:
                    continue
            except ValueError:
                continue
        trusted[sid] = row
    return {sid: row for sid, row in trusted.items() if counts[sid] == 1}, devices, counts


def standard_effective_reads(bundle, persona, modules, scopes):
    """Keep vetted positive fields despite unrelated bad rows, without proving absence."""
    from .module_contract_register import identity_matches
    from .site_comparison import profile_views
    from .switch_replacement import qualified_view

    reads = profile_views(bundle, persona, modules, scopes, "device", require_profile_identity=False)
    output = {}
    for (module, sid), read in reads.items():
        view = read.get("effective_view", {})
        if view.get("status") != "list_parsed":
            output[module, sid] = view, {}, set()
            continue
        field = CONFIG_MODULES[module][0]
        profiles = view["profiles"]
        malformed = set()
        for key, body in profiles.items():
            if identity_matches(key, body, field):
                continue
            malformed.add(key)
            value = body.get(field) if isinstance(body, dict) else None
            if field == "vlan":
                malformed.update(parse_reference_ids(value) or ())
            elif type(value) in (str, int) and str(value).strip():
                malformed.add(str(value))
        if malformed:
            view = {**view, "count_confirmed": False,
                    "profiles": {key: body for key, body in profiles.items() if key not in malformed}}
        view, gaps, uncertain = qualified_view(bundle, persona, sid, "effective", module, view,
                                               require_vlan_fields=False)
        excluded = malformed | uncertain
        gaps.update({key: "profile_identity_unverified" for key in malformed})
        if gaps:
            view = {**view, "count_confirmed": False,
                    "profiles": {key: body for key, body in view["profiles"].items() if key not in excluded}}
        output[module, sid] = view, gaps, excluded
    return output


CONFLICT_KINDS=("count_confirmed_absence","collection_missing_fields","individual_missing_fields",
                "field_presence_difference","list_order_difference","value_difference","mixed_difference",
                "server_count_consistent_omission","server_count_list_unavailable","server_count_mismatch")


def body_conflict_kind(collection, individual):
    """Describe exact body discrepancies, never normalize away evidence."""
    flags=set()
    def visit(left,right):
        if canonical(left)==canonical(right):
            return
        if isinstance(left,dict) and isinstance(right,dict):
            if right.keys()-left.keys():
                flags.add("collection_missing_fields")
            if left.keys()-right.keys():
                flags.add("individual_missing_fields")
            for key in left.keys() & right.keys():
                visit(left[key],right[key])
        elif isinstance(left,list) and isinstance(right,list):
            if sorted(map(canonical,left))==sorted(map(canonical,right)):
                flags.add("list_order_difference")
            else:
                flags.add("value_difference")
        else:
            flags.add("value_difference")
    visit(collection,individual)
    if not flags:
        return None
    if len(flags)==1:
        return next(iter(flags))
    if flags=={"collection_missing_fields","individual_missing_fields"}:
        return "field_presence_difference"
    return "mixed_difference"


def profile_conflict_kind(module, collection, individual):
    """Distinguish the captured servers-count projection from other changes.

    The live probe identifies servers-count, not the documented count-servers.
    Only the sole omitted root field and an exactly equal remaining body
    qualify for this descriptive classification. No raw conflict is suppressed.
    """
    if module=="server-groups" and "servers-count" in collection and "servers-count" not in individual:
        count=collection["servers-count"]
        if type(count) is int and 0<=count<=4294967295 and canonical({k:v for k,v in collection.items() if k!="servers-count"})==canonical(individual):
            servers=individual.get("servers")
            if not isinstance(servers,list):
                return "server_count_list_unavailable"
            return "server_count_consistent_omission" if count==len(servers) else "server_count_mismatch"
    return body_conflict_kind(collection,individual)
