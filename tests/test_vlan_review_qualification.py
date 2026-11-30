import copy
import json
import unittest
from unittest.mock import Mock, patch

from aruba_central.vlan_review_qualification import candidate_requests, qualify_candidate
from test_vlan_change import state, BODY


class VlanReviewQualificationTests(unittest.TestCase):
    def finding(self):
        return {"id": "PRIVATE-candidate", "persona": "ACCESS_SWITCH", "module": "layer2-vlan",
                "identity": "100", "local": BODY.copy(), "action": "promote_local",
                "preview_selectable": True, "sources": [{"scope": "3", "kind": "device"},
                                                         {"scope": "4", "kind": "device"}],
                "placement_options": [{"kind": "site", "scope": "2",
                    "membership_status": "exact_observed_recipient_set",
                    "additional_devices": [], "unknown_membership": [],
                    "intended_devices": [{"scope": "3"}, {"scope": "4"}]}]}

    def test_only_exact_supported_review_choices_are_mapped(self):
        original = self.finding()
        library = {**original, "action": "reuse_library"}
        extra = copy.deepcopy(original)
        extra["placement_options"][0]["additional_devices"] = [{"scope": "5"}]
        rows, counts = candidate_requests([original, library, extra])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["target"], "2")
        self.assertEqual(counts["unsupported_lab_mapping"], 1)
        self.assertEqual(counts["no_exact_supported_destination"], 1)

    def test_live_qualification_reconstructs_without_mutation_or_private_values(self):
        request = candidate_requests([self.finding()])[0][0]
        current = state("promote")
        current["scope_identity"]["3"]["serialNumber"] = "PRIVATE-A"
        current["scope_identity"]["4"]["serialNumber"] = "PRIVATE-B"
        identity = {"region": current["region"], "global_ids": {"1"},
                    "devices": {"3": "PRIVATE-A", "4": "PRIVATE-B"}}
        with patch("aruba_central.vlan_change.perform") as write:
            report = qualify_candidate(Mock(), request, identity, reader=Mock(return_value=current))
            self.assertEqual(report["status"], "read_only_reconstruction_passed")
            self.assertEqual(report["operation_counts"], {"create_local": 1, "delete_local": 2})
            self.assertFalse(report["write_authorized"])
            self.assertNotIn("PRIVATE", json.dumps(report))
            changed = copy.deepcopy(current)
            changed["scope_identity"]["3"]["serialNumber"] = "PRIVATE-other"
            self.assertEqual(qualify_candidate(Mock(), request, identity, reader=Mock(return_value=changed))["status"],
                             "scope_identity_changed")
            changed = copy.deepcopy(current)
            changed["local"]["3"]["100"]["name"] = "PRIVATE-changed"
            self.assertEqual(qualify_candidate(Mock(), request, identity, reader=Mock(return_value=changed))["status"],
                             "saved_source_body_changed")
            write.assert_not_called()

    def test_baseline_reads_even_without_supported_candidate(self):
        import tempfile
        from pathlib import Path
        from aruba_central.vlan_review_qualification import inspect_workspace
        from test_consolidation import fixture
        data = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            name = "config-audit-example.json"
            (Path(tmp) / name).write_text(json.dumps(data))
            with patch("aruba_central.config_app.Workspace.consolidation_snapshot",
                       return_value=[{**self.finding(), "action": "conflict"}]):
                report, context = inspect_workspace(Path(tmp), name)
                self.assertEqual(report["supported_options"], 0)
                self.assertEqual(report["actions"], {"conflict": 1})
                self.assertIsNotNone(context)
                self.assertIsNone(context[4])
                self.assertEqual(context[2]["kind"], "configuration_audit")

    def test_explicit_manifest_never_substitutes_other_destination(self):
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from aruba_central.vlan_review_qualification import inspect_workspace
        from test_consolidation import fixture
        data = fixture()
        data["region"] = "https://de2.api.central.arubanetworks.com"
        original = self.finding()
        with tempfile.TemporaryDirectory() as tmp:
            name = "config-audit-example.json"
            path = Path(tmp) / name
            path.write_text(json.dumps(data))
            workspace = Workspace(tmp)
            bundle = workspace.reviewed_snapshot(name)
            manifest = {"schema":1,"kind":"consolidation_selection","snapshot":name,
                        "snapshot_binding":snapshot_binding(workspace,name,bundle),
                        "selections":[{"id":original["id"],"destination":"library"}]}
            rebuilt = {"selection_manifest":manifest,"recommendations":[original],
                       "validation":{"uncertain_recipient_pairs":0}}
            with patch("aruba_central.config_app.Workspace.consolidation_snapshot",return_value=[original]), \
                 patch("aruba_central.vlan_review_qualification.reconstruct_selection",return_value=rebuilt) as reconstruct, \
                 patch("aruba_central.vlan_review_qualification.saved_identity",return_value={"private":"identity"}):
                report, context = inspect_workspace(tmp,selection_manifest=manifest)
                self.assertEqual(report["status"],"selected_proposal_not_supported")
                self.assertEqual(report["selection_mode"],"explicit_manifest")
                self.assertIsNone(context[4])
                manifest["selections"][0]["destination"] = "2"
                report, context = inspect_workspace(tmp,selection_manifest=manifest)
                self.assertEqual(report["status"],"saved_candidate_selected")
                self.assertEqual(context[4]["target"],"2")
                self.assertNotIn("PRIVATE",json.dumps(report))
                self.assertEqual(reconstruct.call_count,2)
                manifest["selections"].append({"id":"other","destination":"2"})
                with self.assertRaises(ValueError):
                    inspect_workspace(tmp,selection_manifest=manifest)
                with self.assertRaises(ValueError):
                    inspect_workspace(tmp,"different.json",selection_manifest=manifest)

    def test_cli_explicit_blocked_choice_never_contacts_central(self):
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout
        from io import StringIO
        from aruba_central.vlan_review_qualification import main
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            preview = root / "preview.json"
            output = root / "output.json"
            preview.write_text(json.dumps({"selection_manifest":{"kind":"consolidation_selection"},
                                           "recommendations":[{"safe_to_apply":True}]}))
            with patch("sys.argv",["vlan_review_qualification","--directory",tmp,"--preview",str(preview),
                                    "--live","--output",str(output)]), \
                 patch("aruba_central.vlan_review_qualification.inspect_workspace",
                       return_value=({"status":"selected_proposal_not_supported"},(None,None,None,None,None,None))) as inspect, \
                 patch("aruba_central.vlan_review_qualification.Central") as central, redirect_stdout(StringIO()):
                main()
                central.assert_not_called()
                self.assertEqual(inspect.call_args.kwargs["selection_manifest"],{"kind":"consolidation_selection"})
                self.assertEqual(json.loads(output.read_text())["live_qualification"],"selected_proposal_blocked_no_live_requests")


    def test_handoff_only_returns_fresh_private_plan_for_matching_sources(self):
        from aruba_central.vlan_review_qualification import reconstruct_live_candidate
        from aruba_central.vlan_change import prepare
        request=candidate_requests([self.finding()])[0][0]
        current=state("promote")
        current["scope_identity"]["3"]["serialNumber"]="PRIVATE-A"
        current["scope_identity"]["4"]["serialNumber"]="PRIVATE-B"
        identity={"region":current["region"],"global_ids":{"1"},"devices":{"3":"PRIVATE-A","4":"PRIVATE-B"}}
        with patch("aruba_central.vlan_change.perform") as write:
            report,plan=reconstruct_live_candidate(Mock(),request,identity,reader=Mock(return_value=current))
            self.assertEqual(plan,prepare(current,"promote",["3","4"],"2"))
            self.assertFalse(plan["production_qualified"])
            self.assertNotIn("PRIVATE",json.dumps(report))
            current["local"]["3"]["100"]["name"]="Different"
            report,plan=reconstruct_live_candidate(Mock(),request,identity,reader=Mock(return_value=current))
            self.assertIsNone(plan)
            self.assertEqual(report["status"],"saved_source_body_changed")
            write.assert_not_called()


    def test_global_selection_remains_exact(self):
        proposal=self.finding()
        proposal["placement_options"][0].update(kind="global",scope="1")
        rows,_=candidate_requests([proposal])
        self.assertEqual(rows[0]["target"],"1")
        proposal["placement_options"][0]["unknown_membership"]=[{"scope":"5"}]
        rows,_=candidate_requests([proposal])
        self.assertEqual(rows,[])


    def test_explicit_library_readiness_never_emits_executable_plan(self):
        from aruba_central.vlan_review_qualification import reconstruct_live_candidate
        proposal={**self.finding(),"action":"reuse_library"}
        self.assertEqual(candidate_requests([proposal])[0],[])
        request=candidate_requests([proposal],include_library=True)[0][0]
        self.assertIsNone(request["target"])
        current=state("promote")
        current["library"]["100"]=BODY.copy()
        current["scope_identity"]["3"]["serialNumber"]="PRIVATE-A"
        current["scope_identity"]["4"]["serialNumber"]="PRIVATE-B"
        identity={"region":current["region"],"global_ids":{"1"},"devices":{"3":"PRIVATE-A","4":"PRIVATE-B"}}
        with patch("aruba_central.vlan_change.perform") as write:
            report,plan=reconstruct_live_candidate(Mock(),request,identity,reader=Mock(return_value=current))
            self.assertEqual(report["status"],"baseline_qualified_lab_required")
            self.assertIsNone(plan)
            self.assertNotIn("PRIVATE",json.dumps(report))
            self.assertFalse(report["coexistence_verified"])
            write.assert_not_called()


    def test_library_readiness_does_not_accept_ancestor_promotion(self):
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from aruba_central.vlan_review_qualification import inspect_workspace
        from test_consolidation import fixture
        with tempfile.TemporaryDirectory() as tmp:
            name="config-audit-example.json"
            (Path(tmp)/name).write_text(json.dumps(fixture()))
            workspace=Workspace(tmp)
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":name,
                      "snapshot_binding":snapshot_binding(workspace,name,workspace.reviewed_snapshot(name)),
                      "selections":[{"id":self.finding()["id"],"destination":"2"}]}
            with patch("aruba_central.config_app.Workspace.consolidation_snapshot",return_value=[self.finding()]),patch("aruba_central.vlan_review_qualification.reconstruct_selection",return_value={"selection_manifest":manifest}):
                report,context=inspect_workspace(tmp,selection_manifest=manifest,include_library=True)
                self.assertEqual(report["status"],"selected_proposal_not_supported")
                self.assertIsNone(context[4])
