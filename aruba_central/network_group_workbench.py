"""Review all observed network groups, including currently unreferenced names."""
from .central_tool import profile_body
from .standard_evidence import collection_count_qualified, conflicting_profiles
from .policy_network_group_review import (literal_ip_components, literal_group_unions,
                                          explicit_exclusion_review, group_components)

def network_group_workbench(bundle,persona="Library",scope="",*,limit=1000):
    if persona=="Library":
        if scope:
            raise ValueError("Library has no scope selector")
        view=(bundle.get("library") or {}).get("modules",{}).get("net-groups",{})
    else:
        entry=bundle["results"].get(persona)
        if entry is None or not any(s["id"]==scope for s in entry["scopes"]):
            raise ValueError("Unknown network group context")
        records=[r for r in entry["modules"].get("net-groups",{}).get("scope_results",[]) if r["scope"]==scope]
        view=({"status":"ambiguous_scope"} if sum(s["id"]==scope for s in entry["scopes"])!=1 else
              {"status":"ambiguous_collection"} if len(records)>1 else
              records[0].get("effective_view",{}) if records else {})
    profiles=view.get("profiles",{}) if view.get("status")=="list_parsed" else {}
    conflicts=conflicting_profiles(bundle,persona,"net-groups",scope,view,side="library" if persona=="Library" else "effective")
    definitions={key:profile_body(raw) for key,raw in profiles.items() if isinstance(raw,dict) and key not in conflicts}
    rows=[]
    refs=[]
    for identity in sorted(set(profiles)|set(conflicts)):
        if identity in conflicts:
            rows.append({"identity":identity,"state":"individual_evidence_conflict"})
            refs.append({"chain":[],"status":"individual_evidence_conflict","conflicting_identity":identity})
            continue
        body=definitions.get(identity)
        if body is None:
            rows.append({"identity":identity,"state":"unqualified"})
            continue
        parsed=literal_ip_components(body)
        rows.append({"identity":identity,"state":"definition_observed","components":group_components(body),
                     "qualified_items":len(parsed["items"]),"unqualified_items":parsed["unqualified"],
                     "literal_list_complete":not (parsed["unqualified"] or parsed.get("item_list_unqualified") or parsed["truncated"])})
        chain=[]
        seen=set()
        current=identity
        status="chain_limit"
        for _ in range(100):
            if current in seen:
                status="exclusion_cycle"
                break
            if current in conflicts:
                status="individual_evidence_conflict"
                break
            if current not in definitions:
                status="target_not_observed" if collection_count_qualified(view) and current not in profiles else "target_unqualified"
                break
            seen.add(current)
            definition=definitions[current]
            chain.append({"identity":current,"definition":definition})
            if "exclude" not in definition:
                status="chain_observed"
                break
            target=definition["exclude"]
            if not isinstance(target,str) or not target.strip():
                status="exclusion_unqualified"
                break
            current=target
        rows[-1]["exclusion_chain"]={"status":status,"identities":[node["identity"] for node in chain],
                                    "boundary":current if status!="chain_observed" else None}
        ref={"chain":chain,"status":status}
        if status=="individual_evidence_conflict":
            ref["conflicting_identity"]=current
        refs.append(ref)
    from .mixed_family_review import mixed_family_relationships
    return {"definitions":rows,"unions":literal_group_unions(refs,limit=limit),
            "mixed_family_relationships":mixed_family_relationships(definitions,limit=limit),
            "exclusions":explicit_exclusion_review(refs,limit=limit),
            "collection_status":view.get("status","not_collected"),
            "count_confirmed":collection_count_qualified(view),"complete":False,"safe_to_apply":False}
