"""Aggregate Library object workbench evidence without private values."""
from collections import Counter
from .service_overlap_review import service_overlap_review
from .network_group_workbench import network_group_workbench

def anonymous_library_object_qualification(bundle):
    services=service_overlap_review(bundle,"Library","")
    groups=network_group_workbench(bundle)
    def counts(rows,key,allowed):
        return dict(sorted(Counter(r[key] if r[key] in allowed else "other" for r in rows).items()))
    collection_states={"list_parsed","empty_object","not_collected","request_rejected","read_failed","schema_unresolved"}
    def collection(report):
        state=report["collection_status"]
        return {"collection_state":state if state in collection_states else "other","count_confirmed":report["count_confirmed"]}
    return {"services":{**collection(services),
                         "definition_states":counts(services["definitions"],"status",{"literal_ports","protocol_only","individual_only","individual_conflict","unqualified"}),
                         "port_relationships":counts(services["pairs"],"relationship",{"equal_explicit_ports","left_contains_right","right_contains_left","partial_overlap"}),
                         "protocol_relationships":len(services["protocol_pairs"]),
                         "truncated":services["truncated"] or services["protocol_truncated"]},
            "network_groups":{**collection(groups),
                "definition_states":counts(groups["definitions"],"state",{"definition_observed","individual_evidence_conflict","unqualified"}),
                "exclusion_chain_states":counts((r["exclusion_chain"] for r in groups["definitions"] if "exclusion_chain" in r),"status",
                    {"chain_observed","exclusion_cycle","target_not_observed","target_unqualified","individual_evidence_conflict","exclusion_unqualified","chain_limit"}),
                "literal_union_relationships":counts(groups["unions"]["pairs"],"relationship",
                    {"equal_literal_unions","left_contains_literal_union","right_contains_literal_union","partial_overlap"}),
                "mixed_partition_relationships":counts(groups["mixed_family_relationships"]["pairs"],"relationship",
                    {"equal_family_partition","left_contains_family_partition","right_contains_family_partition","partial_overlap"}),
                "qualified_exclusions":groups["exclusions"]["qualified"],"unqualified_exclusions":groups["exclusions"]["unqualified"],
                "truncated":any(groups[k]["truncated"] for k in ("unions","exclusions","mixed_family_relationships"))},
            "complete":False,"safe_to_apply":False}
