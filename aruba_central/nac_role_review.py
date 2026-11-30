"""Correlate exact NAC attribute values with role observations, not rule outcomes.

HPE documents Aruba-User-Role as a RADIUS VSA and its public Configuration
APIs response example includes the defined ATTR_ARUBA_ROLE attribute.
https://www.postman.com/hpe-aruba-networking/new-hpe-aruba-networking-central/request/32717089-c4bc68cf-fa65-45ae-a960-c7ed4c63ee4b
Both explicit forms are candidates; neither proves policy selection.
Other matching values remain candidates without interpreted semantics.
"""
from collections import defaultdict
from .central_tool import canonical, profile_body
from .group_review import device_profile_evidence
from .standard_evidence import collection_count_qualified


def explicit_role_attribute(row):
    return (row["kind"],row["name"]) in (
        ("custom-attr","Aruba-User-Role"),("defined-attr","ATTR_ARUBA_ROLE"))


def role_enforcement_review(bundle, attribute_rows):
    library=(bundle.get("library") or {}).get("modules",{}).get("roles",{})
    lib_profiles=library.get("profiles",{}) if library.get("status")=="list_parsed" else {}
    devices=[]
    identities=set(lib_profiles)
    library_reads=(bundle.get("keyed_profile_details") or {}).get("profiles",{}).get("Library",{}).get("",{}).get("roles",{})
    identities.update(identity for identity,sides in library_reads.items()
                      if sides.get("library",{}).get("status")=="identity_observed"
                      and isinstance(sides["library"].get("profile"),dict))
    for persona,entry in sorted(bundle.get("results",{}).items()):
        views=defaultdict(list)
        for row in entry.get("modules",{}).get("roles",{}).get("scope_results",[]):
            views[row["scope"]].append(row)
        keyed=(bundle.get("keyed_profile_details") or {}).get("profiles",{}).get(persona,{})
        if not views and not any("roles" in modules for modules in keyed.values()):
            continue
        from .fleet_cohorts import cohort_selection
        for scope in cohort_selection(entry["scopes"])["devices"]:
            sid=scope["id"]
            for record in views[sid]:
                view=record.get("effective_view",{})
                if view.get("status")=="list_parsed":
                    identities.update(view.get("profiles",{}))
            for identity,sides in keyed.get(sid,{}).get("roles",{}).items():
                if sides.get("effective",{}).get("status")=="identity_observed" and isinstance(sides["effective"].get("profile"),dict):
                    identities.add(identity)
            devices.append((persona,scope,views[sid]))
    candidates=[]
    for row in attribute_rows:
        value=row["value"]
        if not isinstance(value,str) or not value:
            continue
        explicit=explicit_role_attribute(row)
        if row["kind"]=="defined-attr" and row["name"] in ("ATTR_VLAN_ID","ATTR_VLAN_NAME","ATTR_POLICY_ACTION","ATTR_REAUTH_TIMER"):
            continue
        if not explicit and value not in identities:
            continue
        candidates.append({**row,"role_identity":value,
                           "status":"explicit_role_attribute" if explicit else "exact_role_name_candidate_not_attribute_semantics"})
    visibility={}
    for identity in sorted({row["role_identity"] for row in candidates}):
        raw=lib_profiles.get(identity)
        lib_body=profile_body(raw) if isinstance(raw,dict) else None
        read=library_reads.get(identity,{}).get("library",{})
        individual=read.get("profile")
        conflict=(library.get("status")=="list_parsed" and read.get("status")=="identity_observed" and isinstance(individual,dict) and
                  ((lib_body is not None and canonical(lib_body)!=canonical(profile_body(individual))) or
                   (lib_body is None and collection_count_qualified(library))))
        library_state=("individual_evidence_conflict" if conflict else "observed" if lib_body is not None else
                       "individual_only" if read.get("status")=="identity_observed" and isinstance(individual,dict) else
                       "count_confirmed_absence" if collection_count_qualified(library) else "unverified")
        result=[]
        for persona,scope,records in devices:
            observation=device_profile_evidence(bundle,persona,"roles",scope["id"],records,{identity})[identity]["effective"]
            state={"individual_conflict":"individual_evidence_conflict",
                   "count_confirmed_absent":"count_confirmed_absence",
                   "unqualified":"unverified"}.get(observation["state"],observation["state"])
            body=observation["collection_body"]
            comparison=("unverified" if library_state!="observed" or state!="observed" or body is None else
                        "exact_library_body" if canonical(lib_body)==canonical(body) else "different_library_body")
            result.append({"persona":persona,"scope":scope["id"],"device":scope.get("name") or scope["id"],
                           "status":state,"library_comparison":comparison})
        visibility[identity]={"library_status":library_state,"devices":result,
                             "similar_exact_names":sorted(i for i in identities if i!=identity and i.casefold()==identity.casefold())}
    return {"targets":candidates,"visibility":visibility,"complete":False,"safe_to_apply":False}
