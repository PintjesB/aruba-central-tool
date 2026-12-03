"""Read-only service definition workbench."""
import json
from collections import Counter
from .service_overlap_review import service_overlap_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, persona_label, property_table, empty_collection_evidence
from .workspace_views import load, select, url


def service_overlap_view(workspace, query):
    loaded, empty = load(workspace, query, "Library", "library")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    persona, scope = query.get("persona", "Library"), query.get("scope", "")
    functions = sorted(bundle["results"])
    if persona not in ("Library", *functions):
        raise ValueError("Unknown service review function")
    scopes = [] if persona == "Library" else bundle["results"][persona]["scopes"]
    if persona == "Library" and scope or scope and scope not in {s["id"] for s in scopes}:
        raise ValueError("Unknown service review scope")
    scope_options={"Library":{"scope":[("","Library")]}}
    scope_options.update({p:{"scope":[("","Choose a captured scope")]+[(s["id"],s["kind"].title()+" / "+(s.get("name") or s["id"])) for s in entry["scopes"]]} for p,entry in bundle["results"].items()})
    body = intro("Service definition review", "Compare explicitly captured TCP/UDP port sets within a single configuration context.", picker)
    body += f'<p><a href="{url(root, "library", snapshot=name, module="net-services")}">Return to Library services</a></p>'
    body += (f'<section><form class="filter-bar" data-scope-filters="{e(json.dumps(scope_options,ensure_ascii=False))}" method="get" action="{e(root+"library")}">'
             f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="services">'
             + select("persona", [("Library", "Library")] + [(p, persona_label(p)) for p in functions], persona, "Context")
             + select("scope", scope_options[persona]["scope"], scope, "Scope")
             + '<button type="submit">Review services</button></form>'
             + '<script>document.getElementById("persona").addEventListener("change",()=>{document.getElementById("scope").value="";});</script>'
             + '</section>')
    if persona != "Library" and not scope:
        body += '<p class="filter-hint">Choose a captured scope to review services.</p>'
        return page("Library", body, workspace.nav(name), context_title="Service definition review")
    result = service_overlap_review(bundle, persona, scope)
    if not result["definitions"]:
        body+=empty_collection_evidence(result,"service definitions",url(root,"coverage",snapshot=name))
        return page("Library",body,workspace.nav(name),context_title="Service definition review")
    counts = Counter(row["status"] for row in result["definitions"])
    body += '<p class="compact-review-summary">'+" · ".join('<strong>'+str(value)+'</strong> '+label for label,value in (
        ("observed definitions",len(result["definitions"])),("explicit TCP/UDP",counts["literal_ports"]),
        ("protocol only",counts["protocol_only"]),("unqualified or conflicting",counts["unqualified"]+counts["individual_conflict"]+counts["individual_only"]),
        ("port-set relationships",len(result["pairs"]))))+' · '+e(pretty(result["collection_status"]))+'</p>'
    if result["truncated"]:
        body += '<p class="note">Comparison limit reached. More relationships may exist.</p>'
    body += '<p class="filter-hint">Collection count: ' + ("Confirmed" if result["count_confirmed"] else "Unverified") + '. Coverage and behavioral equivalence remain unverified.</p>'
    def ports(ranges):
        return ", ".join(str(a) if a == b else str(a)+"–"+str(b) for a,b in ranges)
    def profile_link(identity):
        return (url(root,"library",snapshot=name,module="net-services",profile=identity) if persona=="Library"
                else url(root,"report",snapshot=name,persona=persona,scope=scope,module="net-services",identity=identity,view="all"))
    def link(identity):
        return f'<a href="{profile_link(identity)}">{e(identity)}</a>'
    if result["pairs"]:
        body += '<section><h2>Explicit port-set relationships</h2><p>Only qualified literal TCP or UDP definitions participate. Containment concerns configured port sets, not policy rule shadowing.</p>' + table(
            ("Service A","Service B","Protocol","A ports","B ports","Intersection","Relationship"),[
                tr(link(row["left"]),link(row["right"]),e(row["protocol"].upper()),e(ports(row["left_ports"])),
                   e(ports(row["right_ports"])),e(ports(row["common_ports"])),e(pretty(row["relationship"])))
                for row in result["pairs"]],search=True,mobile_records=True)+'</section>'
    else:
        body+='<p class="note">No qualified explicit port-set relationships returned. Unqualified definitions are excluded; equivalence is not established.</p>'
    if result["protocol_pairs"] or result["protocol_truncated"]:
        body += '<section><h2>Explicit protocol-only relationships</h2><p>Equal captured numeric protocol identifiers; no port defaults or service behavior inferred.</p>'+table(
            ("Service A","Service B","IP protocol number","Relationship"),[
                tr(link(r["left"]),link(r["right"]),str(r["ip_protocol_number"]),e(pretty(r["relationship"])))
                for r in result["protocol_pairs"]],search=True)
        if result["protocol_truncated"]:
            body += '<p class="note">Protocol comparison limit reached.</p>'
        body += '</section>'
    body += '<section><h2>Captured service definitions</h2>'+table(("Service","Evidence","Shape","Explicit components","Dependencies"),[
        tr(e(row["identity"]) if row["status"]=="individual_only" or row.get("conflict",{}).get("collection_state")=="count_confirmed_absent" else link(row["identity"]),e(pretty(row["status"])),e(pretty(row["shape"])),
           property_table(row.get("literal") or row.get("protocol") or row.get("individual_definition") or row["components"]),
           f'<a href="{url(root,"impact",snapshot=name,module="net-services",identity=row["identity"],persona=persona,scope=scope)}">Trace consumers</a>')
        for row in sorted(result["definitions"],key=lambda row:(row["status"]=="literal_ports",row["identity"]))],search=True)+'</section>'
    body += '<details class="context-help"><summary>Qualification limits</summary><p>Missing operators, ALG and proxy settings remain unqualified. Equal explicit port sets do not establish equivalent service behavior or safe replacement.</p></details>'
    return page("Library",body,workspace.nav(name), context_title="Service definition review")
