"""Fleet worklist for captured configuration evidence, not operational status."""
from .routing_review import routing_review
from .wireless_review import wireless_review
from .workspace_ui import e, metrics, table, tr
from .workspace_views import url
from .access_review_filters import matching_rows


def fleet_rows(bundle, persona, mode, module="", query=None):
    query = query or {}
    if mode not in ("routing", "wireless"):
        raise ValueError("Unknown access fleet review")
    rows = []
    from .fleet_cohorts import cohort_selection
    for scope in cohort_selection(bundle["results"][persona]["scopes"])["devices"]:
        device = scope["id"]
        if mode == "routing":
            report = routing_review(bundle, persona, device)
            coverage = [r["views"]["effective"] for r in report["coverage"] if not module or r["module"] == module]
            profiles = [r for r in report["rows"] if not module or r["module"] == module]
        else:
            # References are not used for these collection/profile counts.
            report = wireless_review(bundle, persona, device, ())
            coverage = [report["views"]["effective"]]
            profiles = report["rows"]
        association_gaps={}
        if mode=="routing":
            for field,label,positive in (("vrf_review","vrf","same_view_definition_observed"),
                                         ("policy_review","policy","explicit_interface_association")):
                refs=report[field]["references"]
                counts={}
                for ref in refs:
                    if ref["view"]!="effective" or ref["source"]!="collection_body":
                        continue
                    source_module=ref.get("module","vlan-interfaces")
                    if module and module!=source_module:
                        continue
                    state=ref["status"]
                    counts[state]=counts.get(state,0)+1
                association_gaps[label]={"observations":sum(counts.values()),
                                         "review":sum(n for k,n in counts.items() if k!=positive)}
        total_profiles = len(profiles)
        profiles = matching_rows(profiles, query)
        rows.append({"device": device, "name": scope.get("name") or device,
                     "profiles": len(profiles), "total_profiles": total_profiles,
                     "differences": sum(r["comparison"] == "different_body" for r in profiles),
                     "profile_gaps": sum(r["evidence"]["effective"]["state"] not in
                                         ("observed", "count_confirmed_absent") for r in profiles),
                     "collection_gaps": sum(not c["count_confirmed"] for c in coverage),
                     "collection_total": len(coverage), "association_gaps":association_gaps})
    return sorted(rows, key=lambda r: (-r["profile_gaps"], -r["differences"],
                                        -r["collection_gaps"], r["name"].casefold(), r["device"]))


def fleet_view(root, snapshot, bundle, persona, mode, module="", query=None):
    query = query or {}
    rows = fleet_rows(bundle, persona, mode, module, query)
    body = '<section><h2>Fleet configuration evidence</h2><p>Review captured devices in this function. Counts describe saved observations, not operational faults. Unqualified collections can include unavailable or inapplicable modules. Profile counts follow the evidence filters; collection counts and device membership remain independent.</p>'
    body += metrics([("Captured devices", len(rows), "Selected device function"),
                     ("Devices with literal differences", sum(r["differences"] > 0 for r in rows), "Saved versus effective bodies"),
                     ("Devices with profile evidence gaps", sum(r["profile_gaps"] > 0 for r in rows), "Unqualified or disputed profiles"),
                     ("Devices with unqualified collections", sum(r["collection_gaps"] > 0 for r in rows), "Count evidence not established")])
    def link(row):
        target = url(root, "scopes", snapshot=snapshot, mode=mode, persona=persona,
                     device=row["device"], evidence_state=query.get("evidence_state", ""),
                     body_comparison=query.get("body_comparison", ""), **({"module": module} if mode == "routing" else {}))
        return f'<a href="{target}">Review device evidence</a>'
    extra_headers=("VRF references to review","SVI policy references to review") if mode=="routing" else ()
    def extra(row):
        return tuple(f'{row["association_gaps"][key]["review"]} / {row["association_gaps"][key]["observations"]}'
                     for key in ("vrf","policy")) if mode=="routing" else ()
    if mode=="routing":
        body+='<p>Association counts show non-positive effective collection reference observations / all such observations. Zero observations do not establish compatibility. The profile evidence filter does not change these reference counts.</p>'
    body += table(("Device", "Matching / total profiles", "Literal differences", "Profile evidence gaps",
                   "Unqualified collections", *extra_headers, "Review"),
                  [tr(e(r["name"]), f'{r["profiles"]} / {r["total_profiles"]}', str(r["differences"]), str(r["profile_gaps"]),
                      f'{r["collection_gaps"]} / {r["collection_total"]}', *extra(r), link(r)) for r in rows], search=True)
    return body + '</section>'
