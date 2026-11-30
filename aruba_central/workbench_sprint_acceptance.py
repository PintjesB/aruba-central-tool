"""Bounded anonymous acceptance for the five offline engineering work packages.

Run on an existing private saved capture. This tests programmatic evidence
and report generation, not user experience, live semantics, or deployment.
"""
import argparse
import io
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from .config_app import Workspace, audit_files
from .review_dispositions import snapshot_binding
from .central_tool import write_private
from .module_contract_register import module_contract_register
from .prospective_inheritance import prospective_alternatives, REVIEW_FAMILIES
from .destination_review import DestinationEvidence
from .policy_flow_review import action_evidence
from .policy_rule_review import policy_schema_state
from .nac_authorization import policy_review
from .nac_condition_review import criterion_evidence
from .customer_qualification_report import customer_qualification
from .customer_assessment import report_view
from .private_xlsx import customer_assessment_xlsx, NS
from .combined_optimizer import compare_objectives, objective_selection_differences

ANCESTOR_STATES = {"membership_unverified","scope_kind_unqualified","unqualified",
    "atomic_device_identity_or_cardinality_unverified","protected_routing",
    "destination_membership_unverified","destination_source_unverified",
    "device_override_or_source_unverified","higher_precedence_unverified",
    "matching_literal_candidate","different_literal_candidate","atomic_identity_changed"}


def prospective_sample(bundle, limit=20):
    index=DestinationEvidence(bundle)
    counts=Counter()
    families=Counter()
    reasons=Counter()
    by_level=Counter()
    attempted=0
    for persona,entry in sorted(bundle["results"].items()):
        for module in sorted(REVIEW_FAMILIES.intersection(entry["modules"])):
            if attempted>=limit:
                return {"contexts":attempted,"families":dict(families),"outcomes":dict(counts),"blocker_reasons":dict(reasons),"precedence_outcomes":[{"level":level,"status":status,"count":n} for (level,status),n in sorted(by_level.items())],"sample_bound_reached":True}
            chosen=None
            for scope in entry["scopes"]:
                sid=str(scope["id"])
                if scope["kind"]!="device":
                    continue
                view=index.view(persona,sid,module)
                if view.get("status")!="list_parsed":
                    continue
                for identity,raw in sorted(view.get("profiles",{}).items()):
                    if not isinstance(raw,dict):
                        continue
                    ann=raw.get("@")
                    if not isinstance(ann,dict) or ann.get("aruba-annotation:inherited") is not True:
                        continue
                    if index.target(persona,sid,module,identity)["state"]=="definition_observed":
                        chosen=(sid,identity)
                        break
                if chosen is not None:
                    break
            if chosen is None:
                continue
            result=prospective_alternatives(bundle,persona,chosen[0],module,chosen[1])
            attempted+=1
            families[module]+=1
            for row in result["rows"]:
                status=row["status"] if row["status"] in ANCESTOR_STATES else "other"
                counts[status]+=1
                reasons[row["blocker_reason"]]+=1
                by_level[row["kind"],status]+=1
    return {"contexts":attempted,"families":dict(families),"outcomes":dict(counts),"blocker_reasons":dict(reasons),"precedence_outcomes":[{"level":level,"status":status,"count":n} for (level,status),n in sorted(by_level.items())],"sample_bound_reached":False}


def policy_sample(bundle, limit=20):
    index=DestinationEvidence(bundle)
    contexts=[("Library","")]
    contexts += [(persona,str(scope["id"])) for persona,entry in sorted(bundle["results"].items())
                 for scope in entry["scopes"] if scope["kind"]=="device"]
    counts=Counter()
    selected=0
    seen=set()
    from .central_tool import canonical
    for persona,sid in contexts:
        view=index.view(persona,sid,"policies")
        if view.get("status")!="list_parsed":
            continue
        for identity in sorted(view.get("profiles",{})):
            observation=index.target(persona,sid,"policies",identity)
            if observation["state"]!="definition_observed":
                continue
            body=observation["body"]
            if policy_schema_state("policies",body)!="qualified":
                continue
            key=canonical(body)
            if key in seen:
                continue
            if selected>=limit:
                return {"policy_bodies":selected,"action_evidence":dict(counts),"sample_bound_reached":True}
            seen.add(key)
            selected+=1
            for rule in body["security-policy"]["policy-rule"]:
                counts[action_evidence(rule)["state"]]+=1
    return {"policy_bodies":selected,"action_evidence":dict(counts),"sample_bound_reached":False}


def nac_sample(bundle):
    report=policy_review(bundle)
    counts=Counter()
    contexts=0
    truncated=0
    for policy in report["policies"]:
        for condition in [policy["conditions"],*(rule["conditions"] for rule in policy["rules"])]:
            if contexts>=100:
                return {"contexts":contexts,"criterion_evidence":dict(counts),"truncated_contexts":truncated,
                        "sample_bound_reached":True}
            result=criterion_evidence(condition)
            contexts+=1
            truncated+=int(result["truncated"])
            counts.update(row["status"] for row in result["rows"])
    return {"contexts":contexts,"criterion_evidence":dict(counts),"truncated_contexts":truncated,
            "sample_bound_reached":False}


def report_acceptance(workspace,name,bundle):
    detail=customer_qualification(bundle)
    html=report_view(workspace,{"snapshot":name})
    if "Named adapter collection qualification" not in html or "Detailed module rows are included in Excel" not in html:
        raise ValueError("Printable report not generated")
    data=customer_assessment_xlsx(workspace.assessment_snapshot(bundle),bundle=bundle)
    ns={"s":NS}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        filenames=archive.namelist()
        if any("externalLinks/" in filename for filename in filenames):
            raise ValueError("External workbook links")
        sheets=[ET.fromstring(archive.read(filename)) for filename in filenames if filename.startswith("xl/worksheets/") and filename.endswith(".xml")]
        if len(sheets)!=5 or any(sheet.findall(".//s:f",ns) for sheet in sheets):
            raise ValueError("Unexpected workbook structure")
        records=sheets[-1].findall("s:sheetData/s:row",ns)
        if len(records)!=len(detail["rows"])+2:
            raise ValueError("Module worksheet row count mismatch")
        total_cells=records[1].findall("s:c",ns)
        actual=[int(cell.find("s:v",ns).text) for cell in total_cells[1:]]
        if actual!=detail["totals"][1:] or actual[0]!=sum(actual[1:7]):
            raise ValueError("Module worksheet accounting mismatch")
    return {"printable_report_generated":True,"xlsx_generated":True,"xlsx_sheets":len(sheets),
            "module_rows":len(detail["rows"]),"worksheet_totals_reconciled":True,
            "actual_user_usability_verified":False}


def workbench_acceptance(directory,snapshot=None):
    workspace=Workspace(directory)
    files=audit_files(workspace.directory)
    if not files:
        raise ValueError("No saved capture")
    name=snapshot or files[0].name
    bundle=workspace.reviewed_snapshot(name)
    binding=snapshot_binding(workspace,name,bundle)
    contracts=module_contract_register(bundle)
    counts=Counter()
    for row in contracts["rows"]:
        for side in row["observations"].values():
            counts.update(side)
    scenarios=compare_objectives(workspace,name,bundle,limit=10,alternative_limit=3,search_width=1,validation_budget=30)
    differences=objective_selection_differences(scenarios)
    result={"schema":1,"kind":"anonymous_five_workbench_acceptance",
            "module_contracts":{"modules":len(contracts["rows"]),"observations":dict(counts)},
            "prospective":prospective_sample(bundle),
            "optimization":{"objectives":len(scenarios),"validation_attempts":sum(s["attempts"] for s in scenarios.values()),
                            "selection_differences":dict(Counter(r["state"] for r in differences["rows"])),
                            "budget_exhausted_objectives":sum(s["validation_budget_exhausted"] for s in scenarios.values()),
                            "global_optimum_verified":False},
            "policy":policy_sample(bundle),"nac":nac_sample(bundle),
            "customer_report":report_acceptance(workspace,name,bundle),
            "central_api_requests":0,"central_mutations":0,"live_semantics_verified":False,
            "complete":False,"safe_to_apply":False}
    if snapshot_binding(workspace,name,bundle)!=binding:
        raise ValueError("Capture changed")
    result["same_capture_verified"]=True
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",required=True,type=Path)
    parser.add_argument("--snapshot")
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new report filename")
    try:
        report=workbench_acceptance(args.directory,args.snapshot)
        write_private(args.output,report)
    except Exception:
        parser.error("Offline workbench qualification failed; check the unchanged saved capture and local environment.")
    print("Anonymous workbench acceptance saved; live semantics and customer usability remain unverified.")


if __name__=="__main__":
    main()
