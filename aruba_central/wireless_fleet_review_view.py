"""Private cross-AP review, independent of runtime WLAN behavior."""
from collections import Counter
from .wireless_fleet_review import ssid_fleet
from .workspace_ui import e, metrics, pretty, property_table, table, tr
from .workspace_views import url, select
from .fleet_variant_diff import variant_difference_view, fleet_variant_summary
from .access_review_filters import access_summary


def ssid_fleet_view(root, snapshot, bundle, persona, identity="", cohort="", left="", right=""):
    report = ssid_fleet(bundle, persona, identity, cohort)
    selection = report["cohort"]
    from .workspace_ui import data_notes
    notes = [
        "Compare one exact SSID profile identity across captured APs. Different literal bodies may be intentional. This does not establish broadcast or client behavior.",
        "Devices in a group have identical captured effective settings. Group size is not a recommended baseline.",
        "Membership completeness is not established.",
        f"Unresolved membership excluded: {selection['excluded_unknown']}.",
    ]
    if identity:
        preview_counts = Counter(r["effective"] for r in report["rows"])
        notes.append(f'{preview_counts["count_confirmed_absent"]} count-confirmed absent. {len(report["rows"])-preview_counts["observed"]-preview_counts["count_confirmed_absent"]} other evidence states. Effective body variants: {len(report["groups"])}.')
    body = '<section id="wireless-fleet-comparison"><h2>SSID consistency across access points</h2>' + data_notes(*notes)
    body += (f'<form class="filter-bar" method="get" action="{e(root + "scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(snapshot)}">'
             f'<input type="hidden" name="mode" value="wireless"><input type="hidden" name="wireless_task" value="compare">'
             f'<input type="hidden" name="persona" value="{e(persona)}">'
             + select("fleet_cohort", selection["options"], cohort, "Membership cohort")
             + select("fleet_identity", [("", "Select observed SSID")] + [(i, i) for i in report["identities"]], identity, "SSID identity")
             + '<button type="submit">Compare across APs</button></form>')
    membership = f'<span class="status-pill" title="Membership is not fully verified in this snapshot.">{len(selection["devices"])} / {selection["total"]} devices · membership unverified</span>'
    if not identity:
        return body + '</section>'
    rows, groups = report["rows"], report["groups"]
    counts = Counter(r["effective"] for r in rows)
    body += '<div class="wireless-summary-row">' + access_summary([("APs compared",len(rows)),("different configs",len(groups))]) + membership + '</div>'
    def link(row):
        params = {"snapshot":snapshot,"mode":"wireless","persona":persona,"device":row["device"],"fleet_cohort":cohort}
        if row["detail_observed"]:
            params["identity"] = identity
        target = url(root, "scopes", **params)
        if row["detail_observed"]:
            target += "#wireless-detail"
        return f'<a href="{target}">Review AP evidence</a>'
    body += fleet_variant_summary(rows, groups, "group", "APs", include_notes=False)
    body += variant_difference_view(root, {"snapshot":snapshot,"mode":"wireless","persona":persona,
                                          "fleet_identity":identity,"fleet_cohort":cohort}, groups, left, right)
    body += '<details class="fleet-device-evidence" open><summary>Individual device evidence</summary>' + table(("Access point", "Saved evidence", "Effective evidence", "Literal variant", "Review"),
                  [tr(e(r["name"]), e(pretty(r["saved"])), e(pretty(r["effective"])),
                      str(r["group"]) if r["group"] is not None else "Not established", link(r))
                   for r in sorted(rows, key=lambda row: (row["effective"] == "observed", row["name"].casefold(), row["device"]))], search=True) + '</details>'
    return body + '</section>'
