import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.assignment_batch import assignment_batch_review
from aruba_central.config_app import Workspace
from test_group_review import group_fixture
from test_management_review_export import export_query, payload


class AssignmentBatchTests(unittest.TestCase):
    def fixture(self):
        bundle = group_fixture()
        modules = bundle["library"]["modules"]
        modules["roles"] = {"status": "list_parsed", "profiles": {
            "role": {"name": "role", "vlan-parameters": {"wired-access-vlan-id": 30}}}}
        modules["dns"] = {"status": "list_parsed", "profiles": {
            "A": {"name":"A"}, "B": {"name":"B"}}}
        return bundle

    def test_batch_preserves_current_recipient_evidence_and_candidate_order(self):
        bundle = self.fixture()
        result = assignment_batch_review(bundle,"ACCESS_SWITCH",
            [("roles","role"),("layer2-vlan","30")],["6","7"])
        self.assertEqual(result["known_recipient_count"],2)
        self.assertEqual(result["profile_recipient_pairs"],4)
        self.assertEqual(result["review_layers"],[[["layer2-vlan","30"]],[["roles","role"]]])
        self.assertEqual(result["selected_reference_candidates"][0]["devices"],["3","4"])
        self.assertFalse(result["reference_order_complete"])
        self.assertFalse(result["safe_to_apply"])

    def test_atomic_module_collision_and_invalid_selection(self):
        bundle = self.fixture()
        result = assignment_batch_review(bundle,"ACCESS_SWITCH",[("dns","A"),("dns","B")],["6"])
        self.assertEqual(result["atomic_module_collisions"],[{"module":"dns","identities":["A","B"]}])
        for profiles in ([], [("dns","A"),("dns","A")], [("dns","missing")]):
            with self.assertRaises(ValueError):
                assignment_batch_review(bundle,"ACCESS_SWITCH",profiles,["6"])

    def test_cycles_remain_unordered(self):
        bundle = self.fixture()
        bundle["library"]["modules"]["net-groups"] = {"status":"list_parsed","profiles":{
            "A":{"name":"A","exclude":"B"},"B":{"name":"B","exclude":"A"}}}
        result=assignment_batch_review(bundle,"ACCESS_SWITCH",[("net-groups","A"),("net-groups","B")],["6"])
        self.assertEqual(result["review_layers"],[])
        self.assertEqual(result["cycle_or_dependent_nodes"],[["net-groups","A"],["net-groups","B"]])

    def test_batch_workbench_and_bound_export(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(self.fixture()))
            w=Workspace(directory)
            self.assertIn("Plan multiple Library profiles",w.assignments({"snapshot":name}))
            query={"snapshot":name,"mode":"batch","persona":"ACCESS_SWITCH",
                   "profiles":json.dumps([["roles","role"],["layer2-vlan","30"]]),"scope_ids":"6,7"}
            html=w.assignments(query)
            self.assertIn("Candidate dependency review order",html)
            self.assertLess(html.index("<h2>Individual profile reviews</h2>"), html.index("<h2>Candidate dependency review order</h2>"))
            self.assertIn("Inspect full profile review",html)
            request=export_query(html)
            result=payload(w.assignments(request))
            self.assertEqual(result["kind"],"multi-profile-assignment-review")
            self.assertEqual(result["report"]["profile_recipient_pairs"],4)
            self.assertFalse(result["safe_to_apply"])
            with self.assertRaises(ValueError):
                w.assignments({**request,"scope_ids":"6"})


    def test_library_dependency_candidates_do_not_require_known_recipients(self):
        bundle = self.fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["scopes"] = [s for s in entry["scopes"] if s["kind"] != "device"]
        result = assignment_batch_review(bundle,"ACCESS_SWITCH",
            [("roles","role"),("layer2-vlan","30")],["6"])
        self.assertEqual(result["known_recipient_count"],0)
        self.assertEqual(result["review_layers"],[[["layer2-vlan","30"]],[["roles","role"]]])
        edge = result["selected_reference_candidates"][0]
        self.assertEqual(edge["devices"],[])
        self.assertEqual(edge["states"],{})
        self.assertIn(["vlan-parameters","wired-access-vlan-id"],edge["library_paths"])
        self.assertFalse(result["reference_order_complete"])

    def test_vlan_set_members_do_not_become_batch_prerequisites(self):
        bundle = self.fixture()
        bundle["library"]["modules"]["named-vlan"] = {"status":"list_parsed","profiles":{
            "pool":{"name":"pool","vlan":{"vlan-id-ranges":["30"]}}}}
        result=assignment_batch_review(bundle,"ACCESS_SWITCH",[("named-vlan","pool"),("layer2-vlan","30")],["6"])
        self.assertEqual(result["selected_reference_candidates"],[])
        self.assertFalse(result["safe_to_apply"])
