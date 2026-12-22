"""Private cross-device routing evidence, not a topology or forwarding test."""
from collections import Counter
from .routing_fleet_review import FLEET_ROUTING_MODULES, routing_fleet
from .workspace_ui import e, module_label, pretty, property_table, table, tr
from .workspace_views import select, url
from .fleet_variant_diff import variant_difference_view, fleet_variant_summary


def routing_fleet_view(root, snapshot, bundle, persona, module="", identity="", left="", right="", cohort=""):
    if not module:
        module = "vlan-interfaces"
    report = routing_fleet(bundle, persona, module, identity, cohort)
    selection = report["cohort"]
    body = '<section id="routing-fleet-comparison"><h2>Routing profile comparison across devices</h2><p>Compare one captured identity in the selected device function. Addressing and topology-specific differences may be intentional. Identical bodies do not establish equivalent routing behavior.</p>'
    body += (f'<form class="filter-bar" method="get" action="{e(root + "scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(snapshot)}">'
             f'<input type="hidden" name="mode" value="routing"><input type="hidden" name="routing_task" value="compare">'
             f'<input type="hidden" name="persona" value="{e(persona)}">'
             f'<input type="hidden" name="fleet_cohort" value="{e(cohort)}">'
             + select("fleet_module", [(m, module_label(m)) for m in FLEET_ROUTING_MODULES], module, "Profile family")
             + '<button type="submit">Select family</button></form>')
    body += (f'<form class="filter-bar" method="get" action="{e(root + "scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(snapshot)}">'
             f'<input type="hidden" name="mode" value="routing"><input type="hidden" name="routing_task" value="compare">'
             f'<input type="hidden" name="persona" value="{e(persona)}">'
             f'<input type="hidden" name="fleet_module" value="{e(module)}">'
             + select("fleet_cohort", selection["options"], cohort, "Membership cohort")
             + select("fleet_identity", [("", "Select observed identity")] + [(i, i) for i in report["identities"]], identity, "Profile identity")
             + '<button type="submit">Compare across devices</button></form>')
    body += f'<p class="note">Selected captured devices: {len(selection["devices"])} / {selection["total"]}. Unresolved membership excluded: {selection["excluded_unknown"]}. Membership completeness is not established.</p>'
    if not identity:
        return body + '</section>'
    rows, variants = report["rows"], report["variants"]
    counts = Counter(r["effective"] for r in rows)
    summary = [(len(rows),"devices compared"),(len(variants),"literal effective variants"),
               (counts["count_confirmed_absent"],"count-confirmed absent"),
               (len(rows)-counts["observed"]-counts["count_confirmed_absent"],"unknown or disputed")]
    body += '<div class="assignment-summary">' + " · ".join(f'<strong>{value}</strong> {label}' for index,(value,label) in enumerate(summary) if index<2 or value) + '</div>'
    def link(row):
        params = {"snapshot":snapshot, "mode":"routing", "persona":persona, "device":row["device"], "module":module, "fleet_cohort":cohort}
        if row["detail_observed"]:
            params["identity"] = identity
        target = url(root, "scopes", **params)
        return f'<a href="{target}">Review device profile</a>'
    body += fleet_variant_summary(rows, variants, "variant", "devices")
    body += variant_difference_view(root, {"snapshot":snapshot,"mode":"routing","persona":persona,
                                          "fleet_module":module,"fleet_identity":identity,"fleet_cohort":cohort}, variants, left, right)
    body += '<details class="fleet-device-evidence" open><summary>Individual device evidence</summary>' + table(("Device", "Saved evidence", "Effective evidence", "Literal variant", "Review"),
                  [tr(e(r["name"]), e(pretty(r["saved"])), e(pretty(r["effective"])),
                      str(r["variant"]) if r["variant"] is not None else "Not established", link(r))
                   for r in sorted(rows, key=lambda row: (row["effective"] == "observed", row["name"].casefold(), row["device"]))], search=True) + '</details>'
    return body + '</section>'
