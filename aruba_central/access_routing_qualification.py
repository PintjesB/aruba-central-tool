"""Aggregate read-only device reviews without private values or selectors."""
from collections import Counter
from .central_tool import AP_PERSONAS
from .routing_review import ROUTING_FUNCTIONS, routing_review
from .wireless_review import wireless_review

PROFILE_STATES = {"observed", "count_confirmed_absent", "unqualified", "individual_conflict",
                  "individual_only", "ambiguous_collection", "ambiguous_scope"}
COLLECTION_STATES = {"list_parsed", "empty_object", "request_rejected", "read_failed",
                     "schema_unresolved", "not_collected", "ambiguous_collection", "ambiguous_scope"}
COMPARISONS = {"matching_body", "different_body", "effective_only_count_confirmed", "unqualified"}


VRF_STATES = {"same_view_definition_observed", "effective_vrf_not_observed",
              "source_unqualified", "target_unqualified", "reference_unqualified"}
SVI_POLICY_STATES = {"explicit_interface_association", "explicit_role_association_review",
                     "association_unqualified", "effective_policy_not_observed",
                     "source_unqualified", "target_unqualified", "reference_unqualified"}


def allowed(value, choices):
    return value if isinstance(value, str) and value in choices else "other"


def aggregate_access_routing(bundle, references=()):
    """Counts are device/profile observations, never a deployment verdict."""
    results = {}
    for workflow, functions in (("routing", ROUTING_FUNCTIONS), ("wireless", AP_PERSONAS)):
        coverage, profiles, comparisons, associations, access_references = (Counter() for _ in range(5))
        vrf_states, policy_states = Counter(), Counter()
        devices = 0
        for persona, entry in bundle.get("results", {}).items():
            if persona not in functions:
                continue
            from .fleet_cohorts import cohort_selection
            for scope in cohort_selection(entry.get("scopes", []))["devices"]:
                devices += 1
                if workflow == "routing":
                    report = routing_review(bundle, persona, scope["id"])
                    for field, counter, states in (("vrf_review", vrf_states, VRF_STATES), ("policy_review", policy_states, SVI_POLICY_STATES)):
                        for state, count in report.get(field, {}).get("effective_counts", {}).items():
                            if type(count) is not int or count < 0:
                                raise ValueError("Invalid routing evidence count")
                            counter[allowed(state, states)] += count
                    for row in report["coverage"]:
                        for side, view in row["views"].items():
                            coverage[row["module"], side, allowed(view["state"], COLLECTION_STATES), view["count_confirmed"]] += 1
                else:
                    report = wireless_review(bundle, persona, scope["id"], references)
                    for side, view in report["views"].items():
                        coverage["wlan-ssids", side, allowed(view["state"], COLLECTION_STATES), view["count_confirmed"]] += 1
                    for row in report["access_coverage"]:
                        coverage[row["module"], "effective", allowed(row["state"], COLLECTION_STATES), row["count_confirmed"]] += 1
                for row in report["rows"]:
                    module = row.get("module", "wlan-ssids")
                    comparisons[module, allowed(row["comparison"], COMPARISONS)] += 1
                    for side, view in row["evidence"].items():
                        profiles[module, side, allowed(view["state"], PROFILE_STATES)] += 1
                    for association in row.get("vlan_associations", []):
                        associations[association["view"], allowed(association["vlan_state"], PROFILE_STATES),
                                     association["duplicate_effective_svi"]] += 1
                    for ref in row.get("reference_counts", []):
                        access_references[allowed(ref["view"], {"effective", "saved"}),
                                          allowed(ref["status"], {"observed", "definition_observed", "not_observed",
                                                                  "unresolved", "conflicting_observation"})] += ref["count"]
        results[workflow] = {"devices_reviewed": devices,
            "collection_observations": [{"module": m, "view": v, "state": s, "count_confirmed": c, "count": n}
                                        for (m,v,s,c),n in sorted(coverage.items())],
            "profile_observations": [{"module": m, "view": v, "state": s, "count": n}
                                     for (m,v,s),n in sorted(profiles.items())],
            "comparisons": [{"module": m, "state": s, "count": n} for (m,s),n in sorted(comparisons.items())],
            "vlan_associations": [{"view": v, "state": s, "duplicate_effective_svi": d, "count": n}
                                  for (v,s,d),n in sorted(associations.items())],
            "reference_observations": [{"view": v, "state": s, "count": n}
                                       for (v,s),n in sorted(access_references.items())],
            **({"vrf_reference_states": dict(sorted(vrf_states.items())),
                "svi_policy_reference_states": dict(sorted(policy_states.items()))} if workflow == "routing" else {}),
            "complete": False, "operational_behavior_verified": False, "safe_to_apply": False}
    return results
