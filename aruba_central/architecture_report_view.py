"""Printable and exportable private captured network architecture inventory."""
from .architecture_report import architecture_report
from .workspace_views import load,url
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,module_label
from .history_view import private_export
from .customer_assessment import PRINT_CSS

def architecture_report_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    result=architecture_report(bundle)
    body=intro("Captured network architecture","Private inventory and configuration documentation from one saved capture. Not physical topology, verified deployment or complete design documentation.",picker)
    body+='<p class="compact-review-summary">Capture: '+e(result["captured_at"] or "Unavailable")+' · <strong>'+str(len(result["functions"]))+'</strong> device functions · <strong>'+str(sum(len(f["devices"]) for f in result["functions"]))+'</strong> device/function pairs · Assignment capture: '+e(pretty(result["assignment_status"]))+'</p>'
    body+='<div class="report-actions architecture-actions"><button type="button" id="print-architecture">Print / save PDF</button>'
    body+=f'<a class="button" href="{url(root,"architecture-xlsx",snapshot=name)}">Export Excel workbook</a></div>'
    if result["mixed_capture_times"]:body+='<p class="note">Resumed collection: capture contains mixed observation times.</p>'
    for f in result["functions"]:
        persona=f["persona"]
        body+='<section><h2>'+e(pretty(persona))+'</h2><h3>Scope inventory</h3>'+table(("Scope kind","Observed unique IDs"),[tr(e(pretty(k)),str(v)) for k,v in sorted(f["scope_counts"].items())])
        if f["ambiguous_scopes"]:body+='<p>Ambiguous scope identities: '+str(f["ambiguous_scopes"])+'</p>'
        if f.get("unverified_scope_records"):body+='<p>Unverified scope records: '+str(f["unverified_scope_records"])+'</p>'
        def member(d,k):
            v=d["membership"].get(k)
            return e(v["name"]) if v else "Unavailable"
        body+='<h3>Device membership</h3>'+table(("Device","Identity evidence","Site","Collection","Group"),[
            tr(e(d["name"]),e(pretty(d["identity_state"])),member(d,"site"),member(d,"collection"),member(d,"group")) for d in f["devices"]],mobile_records=True)
        body+='<h3>Captured profile families</h3>'+table(("Family","Observed profile identities","Device collections counted"),[
            tr(e(module_label(r["module"])),str(len(r["profiles"])),str(r["coverage"].get("count_confirmed",0))) for r in f["families"]])
        for r in f["families"]:
            if r["profiles"]:
                body+='<h4>'+e(module_label(r["module"]))+'</h4>'+table(("Identity","Observed device contexts"),[tr(e(p["identity"]),str(p["device_count"])) for p in r["profiles"]])
        body+='</section>'
    body+='<section><h2>Library assignment observations</h2>'+table(("Function","Profile family","Records"),[
        tr(e(pretty(r["persona"])),e(module_label(r["module"])),str(r["observations"])) for r in result["assignments"]])
    body+='<p>Contains private names and identities. Share only with authorized recipients. No profile bodies, credentials or client registration records are included.</p>'
    body+='<div class="report-actions">'+private_export("private-network-architecture",{"snapshot":name,"report":result})+'</div></section>'
    body+='<script>document.getElementById("print-architecture").addEventListener("click",()=>window.print());</script>'
    return page("Configuration assessment",body,workspace.nav(name),extra_css=PRINT_CSS+".architecture-actions{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}",context_title="Captured network architecture")
