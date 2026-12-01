"""Private cross-AP review, independent of runtime WLAN behavior."""
from collections import Counter
from .wireless_fleet_review import ssid_fleet
from .workspace_ui import e, metrics, pretty, property_table, table, tr
from .workspace_views import url, select
from .fleet_variant_diff import variant_difference_view, fleet_variant_summary


def ssid_fleet_view(root, snapshot, bundle, persona, identity="", cohort="", left="", right=""):
    report = ssid_fleet(bundle, persona, identity, cohort)
    selection = report["cohort"]
    body = '<section id="wireless-fleet-comparison"><h2>SSID consistency across access points</h2><p>Compare one exact SSID profile identity across captured APs. Different literal bodies may be intentional. This does not establish broadcast or client behavior.</p>'
    body += (f'<form class="filter-bar" method="get" action="{e(root + "scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(snapshot)}">'
             f'<input type="hidden" name="mode" value="wireless">'
             f'<input type="hidden" name="persona" value="{e(persona)}">'
             + select("fleet_cohort", selection["options"], cohort, "Membership cohort")
             + select("fleet_identity", [("", "Select observed SSID")] + [(i, i) for i in report["identities"]], identity, "SSID identity")
             + '<button type="submit">Compare across APs</button></form>')
    body += f'<p class="note">Selected captured devices: {len(selection["devices"])} / {selection["total"]}. Unresolved membership excluded: {selection["excluded_unknown"]}. Membership completeness is not established.</p>'
    if not identity:
        return body + '</section>'
    rows, groups = report["rows"], report["groups"]
    counts = Counter(r["effective"] for r in rows)
    body += metrics([("APs compared", len(rows), "Selected membership cohort"),
                     ("Effective body variants", len(groups), "Qualified literal bodies only"),
                     ("Count-confirmed absent", counts["count_confirmed_absent"], "Not observed in qualified effective collection"),
                     ("Other evidence states", len(rows) - counts["observed"] - counts["count_confirmed_absent"], "Unqualified, individual-only or disputed")])
    def link(row):
        params = {"snapshot":snapshot,"mode":"wireless","persona":persona,"device":row["device"],"fleet_cohort":cohort}
        if row["detail_observed"]:
            params["identity"] = identity
        target = url(root, "scopes", **params)
        if row["detail_observed"]:
            target += "#wireless-detail"
        return f'<a href="{target}">Review AP evidence</a>'
    body += fleet_variant_summary(rows, groups, "group", "APs")
    body += variant_difference_view(root, {"snapshot":snapshot,"mode":"wireless","persona":persona,
                                          "fleet_identity":identity,"fleet_cohort":cohort}, groups, left, right)
    body += '<details class="fleet-device-evidence"><summary>Individual device evidence</summary>' + table(("Access point", "Saved evidence", "Effective evidence", "Literal variant", "Review"),
                  [tr(e(r["name"]), e(pretty(r["saved"])), e(pretty(r["effective"])),
                      str(r["group"]) if r["group"] is not None else "Not established", link(r))
                   for r in sorted(rows, key=lambda row: (row["effective"] == "observed", row["name"].casefold(), row["device"]))], search=True) + '</details>'
    return body + '</section>'
