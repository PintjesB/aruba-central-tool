import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import snapshot_binding
from aruba_central.plan_preflight import revalidate_plan
from test_consolidation import fixture


class PlanPreflightTests(unittest.TestCase):
    def test_exact_newer_evidence_and_changed_assignment_or_device(self):
        with tempfile.TemporaryDirectory() as directory:
            before_name,after_name="config-audit-before.json","config-audit-after.json"
            def capture(time):
                data=fixture()
                data.update(captured_at=time,region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
                for scope in data["results"]["ACCESS_SWITCH"]["scopes"]:
                    if scope["kind"]=="device":
                        scope["metadata"]={"serial":scope["id"]}
                return data
            before=capture("2026-01-01T00:00:00+00:00")
            after=capture("2026-01-02T00:00:00+00:00")
            for name,data in ((before_name,before),(after_name,after)):
                (Path(directory)/name).write_text(json.dumps(data))
            workspace=Workspace(directory)
            original=workspace.reviewed_snapshot(before_name)
            proposal=next(f for f in workspace.consolidation_snapshot(original) if f["action"]=="promote_local")
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":before_name,
                      "snapshot_binding":snapshot_binding(workspace,before_name,original),
                      "selections":[{"id":proposal["id"],"destination":"library"}]}
            report=revalidate_plan(workspace,manifest,after_name,confirmed=True)
            self.assertTrue(report["observed_review_matches"])
            self.assertEqual(report["revalidated_selection"]["snapshot"],after_name)
            from aruba_central.review_manifest import validate_selection
            self.assertTrue(validate_selection(workspace,report["revalidated_selection"])["review_export_gates_passed"])
            from aruba_central.plan_verification_view import preflight_result
            self.assertIn("Save revalidated project",preflight_result(workspace,report))
            self.assertFalse(report["safe_to_apply"])
            self.assertFalse(report["complete"])
            after["library"]["assignments"]["collection_count_verified"]=False
            (Path(directory)/after_name).write_text(json.dumps(after))
            report=revalidate_plan(workspace,manifest,after_name,confirmed=True)
            self.assertIn("library_assignment_evidence_changed",report["rows"][0]["reasons"])
            self.assertIsNone(report["revalidated_selection"])
            self.assertFalse(report["observed_review_matches"])
            del after["library"]["assignments"]["collection_count_verified"]
            after["results"]["ACCESS_SWITCH"]["scopes"][-1]["metadata"]["serial"]="Replaced"
            after["library"]["assignments"]["rows"].append({"profile-type":"layer2-vlan","profile-instance":proposal["identity"],"scope-id":"3","device-function":"ACCESS_SWITCH"})
            (Path(directory)/after_name).write_text(json.dumps(after))
            report=revalidate_plan(workspace,manifest,after_name,confirmed=True)
            self.assertFalse(report["observed_review_matches"])
            self.assertIn("device_identity_unverified",report["rows"][0]["reasons"])
            self.assertIn("library_assignment_evidence_changed",report["rows"][0]["reasons"])
            after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["local_view"]["profiles"]["20"]["name"]="Changed"
            (Path(directory)/after_name).write_text(json.dumps(after))
            report=revalidate_plan(workspace,manifest,after_name,confirmed=True)
            self.assertIn("proposal_evidence_changed_or_missing",report["rows"][0]["reasons"])
            with self.assertRaises(ValueError):
                revalidate_plan(workspace,manifest,after_name)


    def test_different_outside_body_changes_even_when_recommendation_category_is_unchanged(self):
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as directory:
            names=["config-audit-before.json","config-audit-after.json"]
            before=fixture()
            before.update(captured_at="2026-01-01T00:00:00+00:00",region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
            entry=before["results"]["ACCESS_SWITCH"]
            for scope in entry["scopes"]:
                if scope["kind"]=="device":
                    scope["metadata"]={"serial":scope["id"]}
            outside=entry["modules"]["layer2-vlan"]["scope_results"][-1]
            outside["effective_view"]={"status":"list_parsed","count_confirmed":True,
                                      "profiles":{"20":{"vlan":20,"name":"Different A"}}}
            after=deepcopy(before)
            after["captured_at"]="2026-01-02T00:00:00+00:00"
            after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]["effective_view"]["profiles"]["20"]["name"]="Different B"
            for name,data in zip(names,[before,after]):
                (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            bundle=w.reviewed_snapshot(names[0])
            f=next(f for f in w.consolidation_snapshot(bundle) if f["action"]=="promote_local")
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":names[0],
                      "snapshot_binding":snapshot_binding(w,names[0],bundle),"selections":[{"id":f["id"],"destination":"library"}]}
            report=revalidate_plan(w,manifest,names[1],confirmed=True)
            self.assertFalse(report["observed_review_matches"])
            row=report["rows"][0]
            self.assertNotIn("proposal_evidence_changed_or_missing",row["reasons"])
            self.assertIn("exact_profile_evidence_changed",row["reasons"])
            self.assertEqual(len(row["profile_evidence_changes"]),1)
            self.assertEqual(row["profile_evidence_changes"][0]["scope"],"5")
            self.assertFalse(report["safe_to_apply"])


    def test_prerequisite_body_change_is_detected_without_changing_reference_identity(self):
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as directory:
            names=["config-audit-before.json","config-audit-after.json"]
            before=fixture()
            before.update(captured_at="2026-01-01T00:00:00+00:00",region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
            entry=before["results"]["ACCESS_SWITCH"]
            for scope in entry["scopes"]:
                if scope["kind"]=="device":
                    scope["metadata"]={"serial":scope["id"]}
            body={"profile-name":"Test","switchport":{"access-vlan":20}}
            entry["modules"]["sw-port-profiles"]={"scope_results":[
                {"scope":sid,"scope_kind":"device","local_view":{"status":"list_parsed","profiles":{"Test":deepcopy(body)}},
                 "effective_view":{"status":"list_parsed","profiles":{"Test":deepcopy(body)}}} for sid in ("3","4")]}
            after=deepcopy(before)
            after["captured_at"]="2026-01-02T00:00:00+00:00"
            after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]["name"]="Changed target"
            for name,data in zip(names,[before,after]):
                (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            bundle=w.reviewed_snapshot(names[0])
            f=next(f for f in w.consolidation_snapshot(bundle) if f["module"]=="sw-port-profiles" and f["action"]=="promote_local")
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":names[0],
                      "snapshot_binding":snapshot_binding(w,names[0],bundle),"selections":[{"id":f["id"],"destination":"library"}]}
            report=revalidate_plan(w,manifest,names[1],confirmed=True)
            row=report["rows"][0]
            self.assertIn("prerequisite_profile_evidence_changed",row["reasons"])
            self.assertEqual(row["prerequisite_evidence"]["changes"][0]["identity"],"20")
            self.assertEqual(row["profile_evidence_changes"],[])
            self.assertFalse(report["observed_review_matches"])
            from aruba_central.plan_verification_view import preflight_result
            html=preflight_result(w,report)
            self.assertIn("Original proposal",html)
            self.assertIn("Current dependency evidence",html)
            self.assertIn("Changed evidence",html)
            self.assertIn("layer2-vlan / 20",html)
            self.assertIn("Full before/after evidence is retained in the private export.",html)
            self.assertIn("destination_prerequisite_evidence_changed",row["reasons"])
            self.assertIn("Destination prerequisite changes",html)
            self.assertIn("evidence changed",html)



    def test_profile_preflight_retains_pagination_and_all_duplicate_observations(self):
        from copy import deepcopy
        from aruba_central.preflight_evidence import compare_profile_evidence
        a,b = fixture(),fixture()
        rows = b["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows[-1]["effective_view"]["pagination_status"]="request_failed"
        duplicate = deepcopy(rows[2])
        duplicate["effective_view"]["profiles"]["20"]["name"]="Different duplicate"
        rows.append(duplicate)
        changes = compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False)
        by_scope_view = {(r["scope"],r["view"]):r for r in changes}
        self.assertEqual(by_scope_view["5","effective"]["after"]["pagination_status"],"request_failed")
        evidence=by_scope_view["3","effective"]["after"]
        self.assertEqual(evidence["read_status"],"ambiguous_collection")
        self.assertEqual(len(evidence["observations"]),2)
        rows.reverse()
        self.assertEqual(compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False),changes)


    def test_assignment_qualification_changes_even_with_identical_rows(self):
        from copy import deepcopy
        from aruba_central.plan_preflight import assignment_evidence
        row={"scope-id":"3","device-function":"ACCESS_SWITCH","profile-type":"layer2-vlan","profile-instance":"20"}
        other={**row,"profile-instance":"30"}
        before={"library":{"assignments":{"status":"response_received","rows":[row,other],
                   "collection_count_verified":True,"scope_reads":{"ACCESS_SWITCH":{
                       "3":{"status":"response_received"},"4":{"status":"response_received"}}}}},
                "keyed_assignment_details":{"records":[{"selector":row,"status":"identity_observed",
                                                        "body_matches_inventory":True}]}}
        after=deepcopy(before)
        after["library"]["assignments"]["scope_reads"]["ACCESS_SWITCH"]["3"]["status"]="tenant_scope_disagreement"
        self.assertNotEqual(assignment_evidence(before,"layer2-vlan","20"),
                            assignment_evidence(after,"layer2-vlan","20"))
        after=deepcopy(before)
        after["keyed_assignment_details"]["records"][0]["body_matches_inventory"]=False
        self.assertNotEqual(assignment_evidence(before,"layer2-vlan","20"),
                            assignment_evidence(after,"layer2-vlan","20"))
        after=deepcopy(before)
        after["library"]["assignments"]["scope_reads"]["ACCESS_SWITCH"]["4"]["status"]="read_failed"
        self.assertEqual(assignment_evidence(before,"layer2-vlan","20"),
                         assignment_evidence(after,"layer2-vlan","20"))
        self.assertNotEqual(assignment_evidence(before,"layer2-vlan","20",contexts={("ACCESS_SWITCH","4")}),
                            assignment_evidence(after,"layer2-vlan","20",contexts={("ACCESS_SWITCH","4")}))


    def test_transitive_prerequisites_detect_target_body_and_graph_changes(self):
        from copy import deepcopy
        from aruba_central.preflight_evidence import prerequisite_index, compare_transitive_prerequisites
        before=fixture()
        entry=before["results"]["ACCESS_SWITCH"]
        def ref(source_module, source, target_module,target,scope="3",status="observed"):
            return {"persona":"ACCESS_SWITCH","scope":scope,"source_view":"effective",
                "source_module":source_module,"source":source,"target_module":target_module,
                "target":target,"status":status,"path":["reference"]}
        refs=[ref("roles","Guest","policies","Internet"),ref("policies","Internet","layer2-vlan","20"),
              ref("layer2-vlan","20","roles","Guest"),ref("policies","Internet","layer2-vlan","10",scope="4")]
        after=deepcopy(before)
        after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]["name"]="Changed"
        proposal={"module":"roles","identity":"Guest","persona":"ACCESS_SWITCH"}
        report=compare_transitive_prerequisites(before,after,proposal,False,prerequisite_index(refs),prerequisite_index(refs))
        self.assertEqual(report["before_edges"],3)
        self.assertEqual(report["after_edges"],3)
        self.assertEqual(report["target_contexts_checked"],2)
        self.assertEqual([r["identity"] for r in report["changes"]],["20"])
        self.assertFalse(report["removed_or_changed_edges"])
        self.assertFalse(report["safe_to_apply"])
        changed=deepcopy(refs)
        changed[1]["status"]="conflicting_observation"
        report=compare_transitive_prerequisites(before,after,proposal,False,prerequisite_index(refs),prerequisite_index(changed))
        self.assertEqual(report["after_edges"],2)
        self.assertTrue(report["removed_or_changed_edges"])
        self.assertTrue(report["added_or_changed_edges"])
        self.assertFalse(report["added_or_changed_edges"][0]["resolved"])
        report=compare_transitive_prerequisites(before,after,proposal,False,prerequisite_index(refs),prerequisite_index(refs),limit=1)
        self.assertTrue(report["truncated"])

    def test_scope_membership_and_duplicate_inventory_changes_are_preserved(self):
        from copy import deepcopy
        from aruba_central.preflight_evidence import compare_profile_evidence
        a=fixture()
        b=deepcopy(a)
        scope=b["results"]["ACCESS_SWITCH"]["scopes"][2]
        scope["metadata"]={"siteId":200}
        changes=compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False)
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0]["view"],"scope")
        b["results"]["ACCESS_SWITCH"]["scopes"].append({**scope,"metadata":{"siteId":300}})
        changes=compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False)
        self.assertEqual(changes[0]["after"]["kind"],"ambiguous_scope")
        b["results"]["ACCESS_SWITCH"]["scopes"].reverse()
        self.assertEqual(compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False),changes)
