"""Combined review-only optimization scenario and valid selection download."""
import json
from .combined_optimizer import combined_optimization,compare_objectives,objective_selection_differences
from .placement_optimizer import OBJECTIVES
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,persona_label,module_label
from .scenario_ui import SCENARIO_CSS, scenario_summary
from .history_view import private_export

def combined_optimizer_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    objective=query.get("objective","minimize_propagation")
    comparison=query.get("compare","")
    if comparison not in ("","yes"):raise ValueError("Invalid comparison choice")
    if objective not in OBJECTIVES:raise ValueError("Unknown objective")
    persona=query.get("persona","");module=query.get("module","")
    modules=sorted({m for entry in bundle["results"].values() for m in entry["modules"]})
    limit=int(query.get("limit","20"));alternative_limit=int(query.get("alternative_limit","3"))
    if not 1<=limit<=30 or not 1<=alternative_limit<=10:raise ValueError("Invalid scenario search bounds")
    search_width=int(query.get("search_width","1"))
    validation_budget=int(query.get("validation_budget","200"))
    if not 1<=search_width<=5 or not 1<=validation_budget<=500:raise ValueError("Invalid scenario search bounds")
    propagation=query.get("propagation","exclude")
    if propagation not in ("exclude","review"):raise ValueError("Invalid propagation choice")
    body=intro("Combined cleanup plan","Review bounded scenarios. No Central changes.",picker)
    primary=select("objective",[(o,pretty(o)) for o in OBJECTIVES],objective,"Objective")
    primary+=select("persona",[("","All functions")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Function")
    primary+=select("module",[("","All families")]+[(m,module_label(m)) for m in modules],module,"Family")
    advanced=select("propagation",[("exclude","Exclude additional recipients"),("review","Include for explicit review")],propagation,"Propagation")
    advanced+=select("limit",[(str(i),str(i)) for i in sorted({10,20,30,limit})],str(limit),"Proposal limit")
    advanced+=select("alternative_limit",[(str(i),str(i)) for i in sorted({3,5,10,alternative_limit})],str(alternative_limit),"Alternatives per proposal")
    advanced+=select("search_width",[(str(i),label) for i,label in ((1,"Greedy (fast)"),(3,"Three paths"),(5,"Five paths"))]+([(str(search_width),str(search_width)+" paths")] if search_width not in (1,3,5) else []),str(search_width),"Scenario search")
    advanced+=select("validation_budget",[(str(i),str(i)) for i in sorted({100,200,500,validation_budget})],str(validation_budget),"Validation budget")
    advanced+='<label class="scenario-compare"><input type="checkbox" name="compare" value="yes" '+('checked' if comparison=='yes' else '')+'> Compare all three objectives</label>'
    customized=(propagation!="exclude" or limit!=20 or alternative_limit!=3 or search_width!=1 or validation_budget!=200 or comparison=="yes")
    advanced_label="Scenario options (modified)" if customized else "Scenario options"
    body+=f'<section class="scenario-controls" data-no-section-index><form class="scenario-form" method="get" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="combined-optimizer">'+primary+'<details class="scenario-advanced"><summary>'+advanced_label+'</summary><div class="scenario-advanced-fields">'+advanced+'</div></details><button class="primary">Build scenario</button></form></section>'
    comparison_body=""
    if comparison=="yes":
        scenarios=compare_objectives(workspace,name,bundle,allow_additional=propagation=="review",persona=persona,module=module,limit=limit,alternative_limit=alternative_limit,search_width=search_width,validation_budget=validation_budget)
        result=scenarios[objective]
        comparison_body+='<section><h2>Objective comparison</h2><p>Each scenario is separately bounded and validated. Additional recipient counts are proposal-device pairs, not distinct devices. No global optimum is established.</p>'+table(("Objective","Selected","Excluded","Conditional reduction","Additional pairs","Validation budget","Pruned paths","Review"),[
            tr(e(pretty(key)),str(len(s["selected"])),str(len(s["skipped"])),str(s["conditional_reduction"]),str(sum(row["additional"] for row in s["selected"])),e(str(s["attempts"])+"/"+str(s["validation_budget"])+(" (exhausted)" if s["validation_budget_exhausted"] else "")),str(s["pruned_paths"]),f'<a href="{url(root,"assessment",snapshot=name,mode="combined-optimizer",objective=key,propagation=propagation,persona=persona,module=module,limit=limit,alternative_limit=alternative_limit,search_width=search_width,validation_budget=validation_budget)}">Open scenario</a>') for key,s in scenarios.items()])+'</section>'
        differences=objective_selection_differences(scenarios)
        def selection_label(cell):
            if not cell["selected"]:
                return "Not selected"
            if cell["destination"] is None:
                return "Existing action destination"
            return "Library" if cell["destination"]=="library" else "Scope "+str(cell["destination"])
        comparison_body+='<section><h2>Exact objective selection differences</h2><p>Compare proposal IDs and exact destination selectors, not names. Non-selection is not proof of an unsuitable placement; inspect the search budget and exclusions.</p>'+table(
            ("Profile","Function","Comparison",*(pretty(o) for o in OBJECTIVES)),[
                tr(e(r["module"]+" / "+r["identity"]),e(r["persona"]),e(pretty(r["state"])),
                   *(e(selection_label(cell)) for cell in r["objectives"])) for r in differences["rows"]],search=True)+'</section>'
    else:result=combined_optimization(workspace,name,bundle,objective=objective,allow_additional=propagation=="review",persona=persona,module=module,limit=limit,alternative_limit=alternative_limit,search_width=search_width,validation_budget=validation_budget)
    body+='<section class="scenario-results" id="scenario-results"><h2>Selected review scenario</h2>'
    body+=scenario_summary([("selected",len(result["selected"])),("conditional reduction",result["conditional_reduction"]),("alternatives checked",result["attempts"]),("pruned paths",result["pruned_paths"])])
    body+=table(("Profile","Function","Placement","Additional recipients","Not confirmed matching","Conditional reduction"),[
        tr(e(r["module"]+" / "+r["identity"]),e(r["persona"]),e(r["placement"]),str(r["additional"]),str(r["additional_not_confirmed_matching"]),str(r["conditional_reduction"])) for r in result["selected"]],search=True,mobile_records=True)
    if result["manifest"]:
        body+=f'<button type="button" id="scenario-manifest" data-manifest="{e(json.dumps(result["manifest"],ensure_ascii=False))}">Download selection manifest</button><script>document.getElementById("scenario-manifest").addEventListener("click",event=>{{const u=URL.createObjectURL(new Blob([event.currentTarget.dataset.manifest],{{type:"application/json"}}));const a=document.createElement("a");a.href=u;a.download="consolidation-selection.json";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}});</script>'
        body+=f'<details><summary>Save as engineering project</summary><form method="post" action="{e(root+"save-project")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="manifest" value="{e(json.dumps(result["manifest"],ensure_ascii=False))}"><label>Project name<input name="name" maxlength="100" required></label><label>Review notes<textarea name="note" maxlength="2000"></textarea></label><button>Save project</button></form></details>'
        body+=private_export("private-combined-optimization",{"snapshot":name,"scenario":result})
    body+='</section>'+comparison_body+'<section><h2>Excluded proposals</h2>'+table(("Profile","Reason","Search coverage"),[tr(e(r["module"]+" / "+r["identity"]),e(pretty(r["reason"])),e("Unexamined alternatives remain" if r["alternative_search_limited"] else "Ranked alternatives examined")) for r in result["skipped"]],search=True)+'</section>'
    if result["validation_budget_exhausted"]:body+='<p class="note">Validation budget reached. Unexamined alternatives remain.</p>'
    if result["pruned_paths"]:body+='<p class="note">The bounded search discarded lower-ranked partial paths. No global optimum is established.</p>'
    if result["truncated"]:body+='<p class="note">Only the first '+str(limit)+' eligible proposals were considered.</p>'
    if result["excluded_with_unexamined_alternatives"]:body+='<p class="note">'+str(result["excluded_with_unexamined_alternatives"])+' excluded proposals have unexamined alternatives. A bounded search cannot establish that no suitable placement exists.</p>'
    body+='<details class="scenario-support"><summary>Scenario interpretation</summary><p>More reviewed non-overlapping proposals take priority, then the selected objective. Reduction counts definitions, not assignments. Alternatives checked are independent validation calls. Pruned paths do not establish unsuitability. This is not a global optimum or authorization to change Central.</p></details>'
    return page("Configuration assessment",body,workspace.nav(name),extra_css=SCENARIO_CSS,context_title="Combined cleanup plan")
