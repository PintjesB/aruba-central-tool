"""Separate captured Library usage states; never infer unused profiles."""
from .workspace_ui import e, table, tr, badge, persona_label
from .workspace_views import url

STATES = (
    ("shared_devices", "Matching shared definition"),
    ("matching_other_devices", "Matching settings, source not verified"),
    ("different_devices", "Same name, different settings"),
    ("unknown_devices", "Visibility unverified"),
    ("absent_devices", "Profile absent (count confirmed)"),
)


def visibility_filter(usage, selected):
    if selected == "all":
        return set(usage)
    if selected == "individual_conflicts":
        return {identity for identity,u in usage.items() if u.get("library_individual_conflict") or u.get("individual_conflict_devices")}
    if selected == "empty_port_review":
        return {identity for identity,u in usage.items() if u.get("empty_port_review_devices")}
    if selected not in {key for key, _ in STATES}:
        raise ValueError("Unknown Library visibility filter")
    return {identity for identity, u in usage.items() if u.get(selected)}


def usage_summary(root, snapshot, module, usage, selected):
    # Categories may overlap across profiles; do not sum as distinct devices.
    labels = [("all", "All profiles")] + list(STATES) + [("individual_conflicts", "Contradictory individual evidence")]
    if module == "layer2-vlan":
        labels.append(("empty_port_review", "Empty reported ports; review usage"))
    from .workspace_views import select
    choices = [(key, f"{label} ({len(visibility_filter(usage, key))})") for key, label in labels]
    from .workspace_ui import data_notes
    return (f'<section class="filter-section compact-toolbar"><form class="filter-bar compact-toolbar" method="get" action="{e(root+"library")}">'
            f'<input type="hidden" name="snapshot" value="{e(snapshot)}"><input type="hidden" name="module" value="{e(module)}">'
            + select("visibility", choices, selected, "Profile visibility")
            + '<button type="submit">Filter profiles</button></form>'
            + data_notes("Counts are profiles with at least one observation of the selected type. Categories can overlap; none establishes whether a profile is unused.") + '</section>')



def device_visibility(usage, *, root=None, snapshot=None, module=None):
    rows = []
    for key, label in STATES:
        for device in usage.get(key, []):
            action = ""
            if root and snapshot and module and device.get("persona") and device.get("scope"):
                action = f'<a href="{url(root, "report", snapshot=snapshot, persona=device["persona"], scope=device["scope"], module=module, view="all")}">Configuration</a> · '
                action += f'<a href="{url(root, "scopes", snapshot=snapshot, mode="device", persona=device["persona"], device=device["scope"])}">Device review</a>'
            display = "Contradictory individual evidence" if device.get("individual_conflict") else label
            if device.get("effective_conflict") and root and snapshot and module:
                action += f' · <a href="{url(root,"assessment",snapshot=snapshot,mode="keyed",persona=device["persona"],scope=device["scope"],module=module,q=usage["identity"])}">Individual evidence</a>'
            evidence = badge(display, "warn" if key in ("different_devices", "unknown_devices") else "neutral")
            if device.get("visibility_reason"):
                evidence += "<small>" + e(device["visibility_reason"].replace("_", " ").capitalize()) + "</small>"
            if "collection_records" in device:
                evidence += "<small>Collection records: " + str(device["collection_records"]) + "; count: " + ("confirmed" if device["count_confirmed"] else "unverified") + "; individual: " + e(device["individual_status"].replace("_", " ")) + "</small>"
            if device.get("operational_vlan"):
                operational = device["operational_vlan"]
                evidence += '<small>Monitoring: ' + e(operational["status"].replace("_", " ")) + '; ' + e(operational["port_state"].replace("_", " ")) + '</small>'
                evidence += '<small>Observed effective reference records: ' + str(device["observed_effective_reference_count"]) + '</small>'
                if device in usage.get("empty_port_review_devices", []):
                    evidence += '<small>' + badge("Review usage; not proven unused", "warn") + '</small>'
            rows.append(tr(e(device["name"]), e(persona_label(device.get("persona", ""))), evidence, action))
    return '<h3>Observed device visibility</h3><p>Each device/function pair is listed with its captured relationship to this Library definition. Empty reported port lists and zero observed reference records do not prove disuse; traffic, routing, dynamic assignments and uncaptured references remain unverified.</p>' + (
        table(("Device", "Function", "Visibility", "Action"), rows, search=True) if rows else
        '<p class="note">No device observations available; usage is not established.</p>')


def visibility_detail_link(usage, *, root=None, snapshot=None, module=None):
    html = '<h3>Observed device visibility</h3>' + table(("Visibility", "Device/function pairs"), [
        tr(e(label), str(len(usage.get(key, [])))) for key, label in STATES])
    if usage.get("library_individual_conflict"):
        html += '<p class="note">Individual Library evidence contradicts the collection definition.</p>'
    if usage.get("individual_conflict_devices"):
        html += '<p>Contradictory evidence: ' + str(len(usage["individual_conflict_devices"])) + ' device/function pairs, included in visibility-unverified counts.</p>'
    if root and snapshot and module and usage.get("identity"):
        html += f'<p><a href="{url(root, "library", snapshot=snapshot, module=module, profile=usage["identity"])}">Inspect all device observations</a></p>'
    return html
