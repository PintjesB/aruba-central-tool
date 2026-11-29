"""Private cross-AP review, independent of runtime WLAN behavior."""
from collections import Counter
from .wireless_fleet_review import ssid_fleet
from .workspace_ui import e, metrics, pretty, property_table, select, table, tr
from .workspace_views import url


def ssid_fleet_view(root, snapshot, bundle, persona, identity=""):
    report = ssid_fleet(bundle, persona, identity)
    body = '<section><h2>SSID consistency across access points</h2><p>Compare one exact SSID profile identity across captured APs. Different literal bodies may be intentional. This does not establish broadcast or client behavior.</p>'
    body += (f'<form class="filter-bar" method="get" action="{e(root + "scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(snapshot)}">'
             f'<input type="hidden" name="mode" value="wireless">'
             f'<input type="hidden" name="persona" value="{e(persona)}">'
             + select("fleet_identity", [("", "Select observed SSID")] + [(i, i) for i in report["identities"]], identity, "SSID identity")
             + '<button type="submit">Compare across APs</button></form>')
    if not identity:
        return body + '</section>'
    rows, groups = report["rows"], report["groups"]
    counts = Counter(r["effective"] for r in rows)
    body += metrics([("APs compared", len(rows), "Selected captured function"),
                     ("Effective body variants", len(groups), "Qualified literal bodies only"),
                     ("Count-confirmed absent", counts["count_confirmed_absent"], "Not observed in qualified effective collection"),
                     ("Other evidence states", len(rows) - counts["observed"] - counts["count_confirmed_absent"], "Unqualified, individual-only or disputed")])
    def link(row):
        target = url(root, "scopes", snapshot=snapshot, mode="wireless", persona=persona, device=row["device"])
        return f'<a href="{target}">Review AP evidence</a>'
    body += table(("Access point", "Saved evidence", "Effective evidence", "Literal variant", "Review"),
                  [tr(e(r["name"]), e(pretty(r["saved"])), e(pretty(r["effective"])),
                      str(r["group"]) if r["group"] is not None else "Not established", link(r))
                   for r in rows], search=True)
    for group in groups:
        body += f'<details><summary>Variant {group["number"]} · {group["devices"]} APs</summary>' + property_table(group["body"]) + '</details>'
    return body + '</section>'
