"""Read-only network group definition comparisons."""
import json
from .network_group_workbench import network_group_workbench
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, persona_label, property_table, empty_collection_evidence
from .workspace_views import load, select, url

def network_group_workbench_view(workspace,query):
    loaded,empty=load(workspace,query,"Library","library")
    if empty:
        return empty
    root,name,bundle,picker=loaded
    persona,scope=query.get("persona","Library"),query.get("scope","")
    if persona not in ("Library",*bundle["results"]):
        raise ValueError("Unknown network group function")
    scopes=[] if persona=="Library" else bundle["results"][persona]["scopes"]
    scope_options={"Library":{"scope":[("","Library")]}}
    scope_options.update({p:{"scope":[("","Choose a captured scope")]+[(s["id"],s["kind"].title()+" / "+(s.get("name") or s["id"])) for s in entry["scopes"]]} for p,entry in bundle["results"].items()})
    body=intro("Network group definitions","Review literal address components independently of observed policy references.",picker)
    body+=f'<p><a href="{url(root,"library",snapshot=name,module="net-groups")}">Return to Library network groups</a></p>'
    body+=(f'<form class="filter-bar" data-scope-filters="{e(json.dumps(scope_options,ensure_ascii=False))}" method="get" action="{e(root+"library")}">'
           f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="network-groups">'
           +select("persona",[("Library","Library")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Function")
           +select("scope",scope_options[persona]["scope"],scope,"Scope")
           +'<button type="submit">Review groups</button></form>'
           +'<script>document.getElementById("persona").addEventListener("change",()=>{document.getElementById("scope").value="";});</script>')
    if persona!="Library" and not scope:
        body+='<p class="filter-hint">Choose a captured scope to review groups.</p>'
        return page("Library",body,workspace.nav(name))
    result=network_group_workbench(bundle,persona,scope)
    if not result["definitions"]:
        body+=empty_collection_evidence(result,"network group definitions",url(root,"coverage",snapshot=name))
        return page("Library",body,workspace.nav(name),context_title="Network group definitions")
    body+='<p class="compact-review-summary">'+" · ".join('<strong>'+str(value)+'</strong> '+label for label,value in (
        ("observed definitions",len(result["definitions"])),("literal union candidates",len(result["unions"]["pairs"])),
        ("qualified literal exclusions",result["exclusions"]["qualified"])))+' · '+e(pretty(result["collection_status"]))+'</p>'
    def link(identity):
        href=(url(root,"library",snapshot=name,module="net-groups",profile=identity) if persona=="Library"
              else url(root,"report",snapshot=name,persona=persona,scope=scope,module="net-groups",identity=identity,view="all"))
        return f'<a href="{href}">{e(identity)}</a>'
    if result["unions"]["pairs"]:
        body+='<section><h2>Literal address union relationships</h2><p>Compare captured HOST/NETWORK components only; no group equivalence or safe replacement is established.</p>'+table(
            ("Group A","Group B","Shared addresses","Relationship"),[
            tr(link(r["left"]),link(r["right"]),e(r["intersection_address_count"]),e(pretty(r["relationship"]))) for r in result["unions"]["pairs"]],search=True,mobile_records=True)+'</section>'
    else:
        body+='<p class="note">No qualified literal address union relationships returned.</p>'
    mixed=result["mixed_family_relationships"]
    if mixed["pairs"] or mixed["truncated"]:
        body+='<section><h2>Mixed-family literal address partitions</h2><p>Compare fully parsed literal lists by address family. Matching one partition does not establish whole-group equality.</p>'+table(
            ("Group A","Group B","Family","Shared addresses","Relationship"),[
            tr(link(r["left"]),link(r["right"]),"IPv"+str(r["family"]),e(r["intersection_address_count"]),e(pretty(r["relationship"])))
            for r in mixed["pairs"]],search=True)+'</section>'
        if mixed["truncated"]:
            body+='<p class="note">Mixed-family comparison limit reached.</p>'
    if result["exclusions"]["rows"]:
        body+='<section><h2>Explicit single-level address subtraction</h2>'+table(
            ("Group","Excluded group","Removed addresses","Remaining addresses"),[
            tr(link(r["group"]),link(r["excluded_group"]),e(r["removed_address_count"]),e(r["remaining_address_count"])) for r in result["exclusions"]["rows"]],search=True,mobile_records=True)+'</section>'
    else:
        body+='<p class="note">No qualified single-level address subtractions returned.</p>'
    if result["unions"]["truncated"] or result["exclusions"]["truncated"]:
        body+='<p class="note">Comparison limit reached.</p>'
    chains=[r for r in result["definitions"] if "exclusion_chain" in r and
            (len(r["exclusion_chain"]["identities"])>1 or r["exclusion_chain"]["status"]!="chain_observed")]
    if chains:
        body+='<section><h2>Captured exclusion chains</h2><p>Only exact same-context definitions are followed. A chain does not establish effective matching.</p>'+table(
            ("Root group","Observed chain","Evidence","Unqualified boundary"),[
            tr(link(r["identity"]),e(" → ".join(r["exclusion_chain"]["identities"])),
               e(pretty(r["exclusion_chain"]["status"])),e(r["exclusion_chain"]["boundary"] or "None"))
            for r in chains],search=True)+'</section>'
    body+='<section><h2>Captured definitions</h2>'+table(("Group","Evidence","Qualified items","Unqualified items","Components","Dependencies"),[
        tr(link(r["identity"]),e(pretty(r["state"])),str(r.get("qualified_items","Unavailable")),
           str(r.get("unqualified_items","Unavailable")),property_table(r.get("components",{})),
           f'<a href="{url(root,"impact",snapshot=name,module="net-groups",identity=r["identity"],persona=persona,scope=scope)}">Trace consumers</a>')
        for r in result["definitions"]],search=True)+'</section>'
    return page("Library",body,workspace.nav(name),context_title="Network group definitions")
