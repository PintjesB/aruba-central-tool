"""Device-specific review hub for captured configuration and evidence."""
from collections import Counter
from .consolidation import scope_memberships
from .standard_evidence import collection_count_qualified
from .inheritance_review import unique_scope_views
from .workspace_ui import e, page, intro, table, tr, metrics, module_label, persona_label, property_table, status, badge
from .workspace_views import load, url
from .override_view import device_override_rows


def device_review(bundle, persona, device):
    entry = bundle["results"][persona]
    scope_counts=Counter(s["id"] for s in entry["scopes"])
    scopes = {s["id"]: s for s in entry["scopes"] if scope_counts[s["id"]]==1}
    if device not in scopes or scopes[device]["kind"] != "device":
        raise ValueError("Unknown or ambiguous device")
    membership = scope_memberships(entry["scopes"])[device]
    overrides, incomplete = device_override_rows(bundle, persona, device=device)
    by_module = {}
    for finding in overrides:
        counts = by_module.setdefault(finding["module"], Counter())
        counts["local_review"] += 1
        if finding["review_candidate"]:
            counts[finding["removal"]] += 1
    modules = []
    for module, data in sorted(entry["modules"].items()):
        records=data["scope_results"]
        view = unique_scope_views(records).get(device,{})
        ambiguous=sum(v["scope"]==device for v in records)>1
        review = view.get("review", {})
        counts = Counter(p["status"] for p in review.get("profiles", [])) if review.get("qualified") else Counter()
        local=view.get("local_view",{})
        effective=view.get("effective_view",{})
        modules.append({"module": module, "local": "ambiguous_collection" if ambiguous else local.get("status", "not_collected"),
                        "effective": "ambiguous_collection" if ambiguous else effective.get("status", "not_collected"),
                        "local_count_qualified":collection_count_qualified(local),
                        "effective_count_qualified":collection_count_qualified(effective),
                        "ambiguous":ambiguous,
                        "qualified": bool(review.get("qualified")), "device_only": bool(data.get("device_scope_only")),
                        "profiles": sum(counts.values()), "states": dict(counts), "override_counts": dict(by_module.get(module, {}))})
    # Unfiltered requests describe the scope without selecting a device
    # function. Show those independently from typed observations.
    supplemental = []
    for module, data in sorted((bundle.get("unadapted_profiles") or {}).items()):
        for source in data.get("source_views", []):
            if str(source.get("scope")) != str(device) or source.get("persona") not in (persona, "UNFILTERED_SCOPE", "ALL_DEVICE_FUNCTIONS"):
                continue
            views = [source.get(side, {}) for side in ("committed", "effective")]
            supplemental.append({"module": module, "selector": source["persona"],
                                 "committed": views[0].get("status", "not_collected"),
                                 "effective": views[1].get("status", "not_collected"),
                                 "count_confirmed": sum(v.get("collection_count_verified") is True for v in views)})
    from .keyed_evidence_view import keyed_observations
    keyed = []
    # Enumerate only the selected device and explicitly known request selectors.
    evidence = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    subset = {p: {str(device): evidence[p][str(device)]}
              for p in (persona, "ALL_DEVICE_FUNCTIONS", "UNFILTERED_SCOPE")
              if str(device) in evidence.get(p, {})}
    counts = {}
    for row in keyed_observations({"keyed_profile_details": {"profiles": subset}}):
        counts.setdefault(row["persona"], Counter())[row["category"]] += 1
    for selector, count in sorted(counts.items()):
        keyed.append({"selector": selector, "counts": dict(count)})
    return {"device": scopes[device], "membership": {kind: scopes.get(sid) for kind, sid in membership.items()},
            "modules": modules, "supplemental": supplemental, "keyed": keyed, "incomplete": len(incomplete), "safe_to_apply": False}


def device_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    persona, device = query["persona"], query["device"]
    report = device_review(bundle, persona, device)
    label = report["device"].get("name") or device
    params = {"snapshot": name, "persona": persona}
    modules = report["modules"]
    count = Counter()
    for row in modules:
        count.update(row["override_counts"])
    body = intro(label, persona_label(persona) + " · Captured device configuration review", picker)
    body += f'<p><a href="{url(root, "scopes", snapshot=name)}">Back to inventory</a></p>'
    missing_modules = sum(not row["qualified"] for row in modules)
    count_qualified=sum(r["local_count_qualified"] and r["effective_count_qualified"] for r in modules)
    body += '<p class="scope-review-summary"><strong>'+str(len(modules)-missing_modules)+'/'+str(len(modules))+'</strong> comparable modules · <strong>'+str(missing_modules)+'</strong> need evidence review</p>'
    actions_html = '<section><h2>Device review actions</h2>'
    if missing_modules:
        actions_html += '<div class="review-decision"><div><strong>' + e(missing_modules) + ' structured modules need evidence review</strong><p>Incomplete evidence, not a confirmed device fault.</p></div>'
        actions_html += f'<a class="button" href="{url(root, "report", **params, scope=device, view="diagnostics")}">Review incomplete evidence</a></div>'
    actions_html += '<div class="workspace-actions">' + " ".join(
        f'<a class="button" href="{url(root, route, **params, **extra)}">{e(title)}</a>'
        for title, route, extra in (
            ("Structured configuration", "report", {"scope": device, "view": "all"}),
            ("Review local overrides", "overrides", {"device": device}),
            *((("Incomplete evidence", "report", {"scope": device, "view": "diagnostics"}),) if not missing_modules else ()),
            ("Compare with another device", "compare", {"left": device}))) + '</div>'
    actions_html += f'<details class="context-help"><summary>Specialized investigations</summary><div class="workspace-actions"><a class="button" href="{url(root, "scopes", **params, mode="practical", workflow="device", scope=device)}">Prepare targeted live review</a>'
    from .central_tool import PERSONAS, AP_PERSONAS, GATEWAY_PERSONAS
    if persona in PERSONAS | GATEWAY_PERSONAS:
        actions_html += f'<a class="button" href="{url(root, "scopes", **params, mode="routing", device=device)}">Review routing configuration</a>'
    if persona in AP_PERSONAS:
        actions_html += f'<a class="button" href="{url(root, "scopes", **params, mode="wireless", device=device)}">Review wireless access configuration</a>'
    if persona in PERSONAS:
        from .operations_view import device_key
        actions_html += f'<a class="button" href="{url(root, "operations", snapshot=name, mode="replace", source=device_key(persona, device))}">Replace this switch</a>'
        actions_html += f'<a class="button" href="{url(root, "scopes", **params, mode="security", device=device)}">Review switch security settings</a>'
    actions_html += '</div></details></section><details><summary>Review counts and qualifications</summary>' + table(("Evidence","Observed"),[
        tr("Count-qualified saved/effective read pairs",f"{count_qualified}/{len(modules)}"),
        tr("Matching fallback candidates",str(count["review_removal"])),
        tr("Removal candidates needing validation",str(count["verification_required"])),
        tr("Higher-scope differences",str(count["higher_scope_differs"]))])
    actions_html += '<p class="muted">Matching fallback is review-only, not proven safe. Uncounted collections do not prove absence.</p></details>'
    membership_html = '<details><summary>Observed scope membership</summary>' + table(("Scope type", "Scope", ""), [
        tr(e(kind.title()), e((scope.get("name") or scope["id"]) if scope else "Not established"),
           f'<a href="{url(root, "report", **params, scope=scope["id"], view="all")}">Inspect configuration</a>' if scope else "")
        for kind, scope in report["membership"].items()]) + '</details>'
    rows = []
    for row in sorted(modules, key=lambda row: (row["qualified"], row["module"])):
        module = row["module"]
        c = row["override_counts"]
        actions = f'<a href="{url(root, "report", **params, scope=device, module=module, view="all")}">Configuration</a>'
        if not row["qualified"]:
            actions += f' · <a href="{url(root, "report", **params, scope=device, module=module, view="diagnostics")}">Evidence gap</a>'
        if not row["device_only"]:
            actions += f' · <a href="{url(root, "overrides", **params, device=device, module=module, result="all")}">Overrides</a>'
        if row["qualified"] and not row["device_only"]:
            local_review = str(c.get("local_review", 0))
            cleanup = (f'<strong>{c.get("review_removal", 0)}</strong> matching fallback'
                       f'<small>{c.get("verification_required", 0)} need validation · {c.get("higher_scope_differs", 0)} higher-scope differences</small>')
        else:
            local_review = "Not assessed"
            cleanup = '<span class="muted">Not assessed</span>'
        reads = '<div class="device-read-pair"><small>Saved</small>' + status(row["local"]) + '<small>'+("Count qualified" if row["local_count_qualified"] else "Count unverified")+'</small><small>Effective</small>' + status(row["effective"]) + '<small>'+("Count qualified" if row["effective_count_qualified"] else "Count unverified")+'</small></div>'
        comparison = badge("Ambiguous collection" if row["ambiguous"] else "Comparable" if row["qualified"] else "Evidence gap", "good" if row["qualified"] else "warn")
        rows.append(tr(f'<strong>{e(module_label(module))}</strong><small>{e(module)}</small>', comparison,
                       cleanup, str(row["profiles"]) if row["qualified"] else "Unknown",
                       local_review, '<details><summary>Saved / effective</summary>' + reads + '</details>', actions))
    body += '<section id="device-module-worklist" data-no-section-index><h2>Configuration by module</h2>' + table(("Module", "Comparison", "Removal review", "Profiles", "Local definitions", "Collection evidence", "Actions"), rows, search=True) + '</section>'
    body += actions_html + membership_html
    supplemental = report["supplemental"]
    if supplemental:
        body += '<details><summary>Supplemental configuration evidence</summary><p>Additional raw observations at this exact device scope. Unfiltered reads do not establish device-function applicability.</p>'
        body += table(("Module", "Request selector", "Committed read", "Effective read", "Count-confirmed reads", ""), [
            tr(e(module_label(row["module"])), e(persona_label(row["selector"])), status(row["committed"]), status(row["effective"]),
               str(row["count_confirmed"]) + "/2",
               f'<a href="{url(root, "unadapted", snapshot=name, persona=row["selector"], module=row["module"], scope=device)}">Inspect complete response</a> · '
               f'<a href="{url(root, "report", snapshot=name, mode="search", persona=row["selector"], module=row["module"], scope=device, q=device)}">Search captured settings</a>')
            for row in supplemental], search=True) + '</details>'
    if report["keyed"]:
        body += '<details><summary>Individual profile evidence</summary><p>Individual reads and collection-only markers are separate. Review discrepancies in the exact device scope and request selector.</p>'
        rows = []
        for row in report["keyed"]:
            c = row["counts"]
            selector = row["selector"]
            links = f'<a href="{url(root, "assessment", snapshot=name, mode="keyed", persona=selector, scope=device)}">Review discrepancies</a>'
            links += f' · <a href="{url(root, "assessment", snapshot=name, mode="keyed", persona=selector, scope=device, category="all")}">All observations</a>'
            rows.append(tr(e(persona_label(selector)), str(c.get("unqualified", 0)), str(c.get("different", 0) + c.get("order_only", 0)),
                           str(c.get("not_compared", 0)), str(c.get("identical", 0)), str(c.get("sampled", 0)), links))
        body += table(("Request selector", "Unqualified", "Different", "Not compared", "Exact matches", "Collection-only", ""), rows) + '</details>'
    body += '<p class="note">Structured module counts only. Unknown membership and unqualified reads are not evidence of absence. Device-only modules are not assessed for reusable profile cleanup. No live changes.</p>'
    body += '<details><summary>Captured device inventory metadata</summary>' + property_table(report["device"].get("metadata") or {}) + '</details>'
    return page("Scopes", body, workspace.nav(name), extra_css=DEVICE_CSS, context_title="Device review")


DEVICE_CSS = """
.scope-review-summary{margin:0 0 12px;color:var(--muted)}
.scope-review-summary strong{color:var(--text);font-variant-numeric:tabular-nums}

.device-read-pair { display:grid; grid-template-columns:auto minmax(0,1fr); align-items:center; gap:5px 8px; }
.device-read-pair small { color:var(--muted); margin:0; }
.device-read-pair .tag { justify-self:start; white-space:normal; }
"""
