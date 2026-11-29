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
        total_profiles = len(profiles)
        profiles = matching_rows(profiles, query)
        rows.append({"device": device, "name": scope.get("name") or device,
                     "profiles": len(profiles), "total_profiles": total_profiles,
                     "differences": sum(r["comparison"] == "different_body" for r in profiles),
                     "profile_gaps": sum(r["evidence"]["effective"]["state"] not in
                                         ("observed", "count_confirmed_absent") for r in profiles),
                     "collection_gaps": sum(not c["count_confirmed"] for c in coverage),
                     "collection_total": len(coverage)})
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
    body += table(("Device", "Matching / total profiles", "Literal differences", "Profile evidence gaps",
                   "Unqualified collections", "Review"),
                  [tr(e(r["name"]), f'{r["profiles"]} / {r["total_profiles"]}', str(r["differences"]), str(r["profile_gaps"]),
                      f'{r["collection_gaps"]} / {r["collection_total"]}', link(r)) for r in rows], search=True)
    return body + '</section>'
