"""Literal address component unions partitioned by IP family."""
from ipaddress import IPv4Address,IPv6Address
from .policy_network_group_review import literal_ip_components
from .service_overlap_review import port_intersection

def mixed_family_relationships(definitions,*,limit=1000,comparison_limit=50000):
    groups=[]
    unqualified=0
    for identity,body in sorted(definitions.items()):
        parsed=literal_ip_components(body)
        if not parsed["items"] or parsed["unqualified"] or parsed.get("item_list_unqualified") or parsed["truncated"]:
            unqualified+=1
            continue
        partitions={}
        for family in (4,6):
            merged=[]
            for low,high in sorted((r["low"],r["high"]) for r in parsed["items"] if r["version"]==family):
                if merged and low<=merged[-1][1]+1:
                    merged[-1][1]=max(merged[-1][1],high)
                else:
                    merged.append([low,high])
            if merged:
                partitions[family]=merged
        groups.append((identity,body.get("netdestination-type")=="IPV4_IPV6_MIXED",partitions))
    pairs=[]
    comparisons=0
    def result(truncated):
        return {"pairs":pairs,"comparisons":comparisons,"truncated":truncated,
                "unqualified_lists":unqualified,"whole_group_equivalence_verified":False,"safe_to_apply":False}
    for i,(left,mixed,a) in enumerate(groups):
        for right,other_mixed,b in groups[i+1:]:
            if comparisons>=comparison_limit:
                return result(True)
            comparisons+=1
            if not (mixed or other_mixed):
                continue
            for family in sorted(a.keys()&b.keys()):
                common=port_intersection(a[family],b[family])
                if not common:
                    continue
                if len(pairs)>=limit:
                    return result(True)
                relation=("equal_family_partition" if a[family]==b[family] else
                          "left_contains_family_partition" if common==b[family] else
                          "right_contains_family_partition" if common==a[family] else "partial_overlap")
                address=IPv4Address if family==4 else IPv6Address
                pairs.append({"left":left,"right":right,"family":family,"relationship":relation,
                              "intersection_address_count":str(sum(hi-lo+1 for lo,hi in common)),
                              "intersection":[[str(address(lo)),str(address(hi))] for lo,hi in common],
                              "match_set_verified":False})
    return result(False)
