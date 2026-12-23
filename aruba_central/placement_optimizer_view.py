"""Review ranked placement alternatives without constructing deployment changes."""
from .placement_optimizer import placement_optimizer,OBJECTIVES
from .workspace_views import load,url,select
from .workspace_ui import e,page,profile_cell,intro,table,tr,pretty,inspect,persona_label,module_label
from .scenario_ui import SCENARIO_CSS, scenario_summary

def optimizer_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    objective=query.get("objective","minimize_propagation")
    from .combined_optimizer import scenario_findings
    persona=query.get("persona","");module=query.get("module","")
    findings=scenario_findings(bundle,workspace.consolidation_snapshot(bundle),persona,module)
    report=placement_optimizer(bundle,findings,objective=objective)
    modules=sorted({m for entry in bundle["results"].values() for m in entry["modules"]})
    body=intro("Placement ranking","Rank existing review candidates. No Central changes.",picker)
    body+=f'<section class="scenario-controls" data-no-section-index><form class="scenario-form" method="get" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="optimizer">'+select("objective",[(o,pretty(o)) for o in OBJECTIVES],objective,"Objective")+select("persona",[("","All functions")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Function")+select("module",[("","All families")]+[(m,module_label(m)) for m in modules],module,"Family")+'<button class="primary">Rank alternatives</button></form></section>'
    rows=[]
    for row in report["rows"]:
        options=row["options"]
        detail=table(("Placement","Additional recipients","Additional not confirmed matching","Uncertain membership","Reference gaps","Conditional reduction"),[
            tr(e(o["label"]),str(o["additional"]),str(o["additional_not_confirmed_matching"]),str(o["unknown"]),str(o["reference_gaps"]),str(o["conditional_reduction"])) for o in options])
        rows.append(tr(profile_cell(row),e(persona_label(row["persona"])),str(row["sources"]),
                       e(options[0]["label"] if options else "No option"),
                       inspect("Placement alternatives: "+row["identity"],detail,"Compare alternatives"),
                       f'<a href="{url(root,"advisor",snapshot=name,finding=row["action"],group=row["id"])}">Review proposal</a>'))
    body+='<section class="scenario-results" id="scenario-results"><h2>Ranked placement alternatives</h2>'+scenario_summary([("eligible proposals",report["eligible"]),("compared",len(report["rows"]))])+table(("Profile","Function","Sources","First review option","Alternatives","Review"),rows,search=True,mobile_records=True)+'</section>'
    body+=f'<p><a class="button quiet" href="{url(root,"assessment",snapshot=name,mode="combined-optimizer",objective=objective,persona=persona,module=module)}">Build combined scenario</a></p>'
    body+='<details class="scenario-support"><summary>Placement interpretation</summary><p>Unknown membership, missing references and truncation rank before the selected objective. Reduction is conditional per proposal. Do not sum overlapping proposals; assignments, module applicability and behavioral equivalence remain unverified.</p></details>'
    if report["truncated"]:body+='<p class="note">Only the largest 100 eligible proposals were compared.</p>'
    return page("Configuration assessment",body,workspace.nav(name),extra_css=SCENARIO_CSS,context_title="Placement ranking")
