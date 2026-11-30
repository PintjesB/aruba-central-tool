import copy
import unittest
from unittest.mock import Mock, patch

from aruba_central.vlan_change import (prepare, execute, transition, inverse, perform, direct_state,
                         device_state, writable, digest, preflight)

BODY = {"vlan": 100, "name": "Example", "enable": True}
LOCAL = {"aruba-annotation:object_type": "LOCAL", "aruba-annotation:inherited": False,
         "aruba-annotation:is_default": False}
SHARED = {**LOCAL, "aruba-annotation:object_type": "SHARED"}
INHERITED = {**LOCAL, "aruba-annotation:inherited": True}


def state(mode):
    ids = ("1", "2", "3", "4")
    st = {"region": "https://de2.api.central.arubanetworks.com", "persona": "ACCESS_SWITCH",
          "vlan": "100", "scope_identity": {i: {"entity": i} for i in ids},
          "kinds": {"1": "global", "2": "site", "3": "device", "4": "device"},
          "memberships": {i: {"global": "1", "site": "2", "group": None,
                              "collection": None, "complete": True} for i in ("3", "4")},
          "local": {i: {} for i in ids}, "effective": {i: {} for i in ids},
          "annotations": {i: {} for i in ids}, "assignments": [], "library": {},
          "svis": {"3": [], "4": []}, "operational": {"3": {"name": "Example"}, "4": {"name": "Example"}},
          "dependencies": {"3": {"roles": {}}, "4": {"roles": {}}}}
    for i in ("3", "4"):
        st["local"][i]["100"] = copy.deepcopy(BODY)
        st["effective"][i]["100"] = copy.deepcopy(BODY)
        st["annotations"][i]["100"] = LOCAL.copy()
    if mode == "remove":
        st["local"]["1"]["100"] = BODY.copy()
        st["effective"]["1"]["100"] = BODY.copy()
        st["annotations"]["1"]["100"] = LOCAL.copy()
    return st


class Simulator:
    def __init__(self, initial, fail_verification=False):
        self.state = copy.deepcopy(initial)
        self.calls = []
        self.fail_verification = fail_verification

    def read(self, *_):
        return copy.deepcopy(self.state)

    def write(self, _client, _persona, vid, op):
        self.calls.append(op["kind"])
        self.state = transition(self.state, op)
        sid, kind = op.get("scope"), op["kind"]
        if kind == "create_local":
            self.state["annotations"][sid][vid] = LOCAL.copy()
            self.state["effective"][sid][vid] = op["body"].copy()
            if sid in ("3", "4"):
                self.state["operational"][sid]["name"] = "Example"
        elif kind == "delete_local":
            if sid in ("3", "4"):
                self.state["annotations"][sid][vid] = INHERITED.copy()
                if self.fail_verification:
                    self.state["operational"][sid]["name"] = "Changed"
            else:
                self.state["effective"][sid].pop(vid, None)
                self.state["annotations"][sid].pop(vid, None)
        elif kind == "assign":
            self.state["annotations"][sid][vid] = SHARED.copy()
            self.state["effective"][sid][vid] = self.state["library"][vid].copy()
        elif kind == "unassign":
            self.state["effective"][sid].pop(vid, None)
            self.state["annotations"][sid].pop(vid, None)


class VlanChangeTests(unittest.TestCase):
    def test_remove_promote_and_library(self):
        for mode, expected in (("remove", ["delete_local", "delete_local"]),
                               ("promote", ["create_local", "delete_local", "delete_local"]),
                               ("library", ["create_shared", "assign", "delete_local", "delete_local"])):
            with self.subTest(mode=mode):
                initial = state(mode)
                plan = prepare(initial, mode, ["4", "3"], None if mode == "remove" else "2")
                sim = Simulator(initial)
                journal = Mock()
                with patch("aruba_central.vlan_change.perform", side_effect=sim.write):
                    result = execute(Mock(), plan, journal, reader=sim.read, pause=lambda _: None)
                self.assertEqual(result, "verified_complete")
                self.assertEqual(sim.calls, expected)
                self.assertEqual(device_state(initial), device_state(sim.state))
                self.assertNotIn("100", sim.state["local"]["3"])
                self.assertTrue(any(call.args[0] == "verified_complete" for call in journal.record.call_args_list))

    def test_drift_and_conflicting_ancestor_and_extra_recipients_block(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        sim = Simulator(initial)
        sim.state["operational"]["3"]["name"] = "Changed"
        with patch("aruba_central.vlan_change.perform") as write:
            with self.assertRaises(ValueError):
                execute(Mock(), plan, Mock(), reader=sim.read)
            write.assert_not_called()
        initial["effective"]["2"]["100"] = {**BODY, "name": "Different"}
        with self.assertRaises(ValueError):
            prepare(initial, "remove", ["3", "4"])
        initial = state("promote")
        initial["memberships"]["5"] = initial["memberships"]["4"].copy()
        with self.assertRaises(ValueError):
            prepare(initial, "promote", ["3", "4"], "2")
        with self.assertRaises(ValueError):
            writable({**BODY, "is-l3-vlan": True})
        with self.assertRaises(ValueError):
            writable({**BODY, "unknown": False})

    def test_rollback_restores_before_removing_destination(self):
        initial = state("library")
        plan = prepare(initial, "library", ["3", "4"], "2")
        sim = Simulator(initial, fail_verification=True)
        with patch("aruba_central.vlan_change.perform", side_effect=sim.write):
            result = execute(Mock(), plan, Mock(), reader=sim.read, attempts=1)
        self.assertEqual(result, "restored")
        self.assertEqual(sim.calls, ["create_shared", "assign", "delete_local",
                                     "create_local", "unassign", "delete_shared"])
        self.assertEqual(direct_state(initial), direct_state(sim.state))
        self.assertEqual(device_state(initial), device_state(sim.state))

    def test_uncertain_write_never_retries_or_rolls_back_blindly(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        sim = Simulator(initial)
        with patch("aruba_central.vlan_change.perform", side_effect=TimeoutError) as write:
            result = execute(Mock(), plan, Mock(), reader=sim.read)
        self.assertEqual(result, "manual_recovery_required")
        write.assert_called_once()

    def test_explicit_api_contracts(self):
        client = Mock()
        perform(client, "ACCESS_SWITCH", "100", {"kind": "create_local", "scope": "123", "body": BODY})
        client.change.assert_called_once_with("POST", "/network-config/v1alpha1/layer2-vlan/100",
            {"object-type": "LOCAL", "scope-id": "123", "device-function": "ACCESS_SWITCH"}, BODY)
        client.reset_mock()
        perform(client, "ACCESS_SWITCH", "100", {"kind": "assign", "scope": "123"})
        client.change.assert_called_once_with("POST", "/network-config/v1alpha1/config-assignments", {},
            {"config-assignment": [{"scope-id": "123", "device-function": "ACCESS_SWITCH",
                                     "profile-type": "layer2-vlan", "profile-instance": "100"}]})
        client.reset_mock()
        perform(client, "ACCESS_SWITCH", "100", {"kind": "unassign", "scope": "123"})
        client.change.assert_called_once_with("DELETE",
            "/network-config/v1alpha1/config-assignments/123/ACCESS_SWITCH/layer2-vlan/100", {}, None)

    def test_preflight_is_read_only_and_exposes_drift(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        sim = Simulator(initial)
        with patch("aruba_central.vlan_change.perform") as write:
            result = preflight(Mock(), plan, reader=sim.read)
            self.assertEqual(result["status"], "fresh_plan_matches")
            self.assertFalse(result["write_authorized"])
            self.assertFalse(result["write_permissions_verified"])
            self.assertEqual(result["central_mutations"], 0)
            sim.state["dependencies"]["3"]["roles"]["r"] = {"name": "r"}
            result = preflight(Mock(), plan, reader=sim.read)
            self.assertEqual(result["status"], "plan_drift_detected")
            self.assertEqual(result["changed_sections"], ["dependencies"])
            sim.state["svis"]["3"] = ["100"]
            self.assertEqual(preflight(Mock(), plan, reader=sim.read)["status"], "plan_reconstruction_blocked")
            write.assert_not_called()
        result = preflight(Mock(), plan, reader=Mock(side_effect=ValueError))
        self.assertEqual(result["status"], "capture_unqualified")

    def test_dependency_drift_prevents_any_mutation(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        changed = copy.deepcopy(initial)
        changed["dependencies"]["3"]["roles"]["r"] = {"name": "r"}
        reader = Mock(side_effect=[initial, changed, initial])
        with patch("aruba_central.vlan_change.perform") as write:
            result = execute(Mock(), plan, Mock(), reader=reader, attempts=1)
            self.assertEqual(result, "blocked_before_write")
            write.assert_not_called()

    def test_strict_vlan_count_rejects_unconfirmed_scope(self):
        from aruba_central.central_tool import vlan_rows, VLANResponseError
        client = Mock()
        client.get.return_value = {"l2-vlan": [BODY]}
        params = {"view-type": "LOCAL", "scope-id": "3", "effective": "true"}
        self.assertEqual(vlan_rows(client, **params), [BODY])
        with self.assertRaises(VLANResponseError):
            vlan_rows(client, require_count=True, **params)
        client.get.return_value = {"metadata": {"total": 1}, "l2-vlan": [BODY]}
        self.assertEqual(vlan_rows(client, require_count=True, **params), [BODY])
        client.get.return_value = {"metadata": {"count_objects_in_module": {"ANY": 2}}, "l2-vlan": [BODY]}
        with self.assertRaises(VLANResponseError):
            vlan_rows(client, require_count=True, **params)

    def test_dangling_library_assignment_and_noncanonical_vlan_identity_block(self):
        from aruba_central.vlan_change import assignment_tuple
        initial = state("library")
        initial["assignments"] = [["999", "AGG_SWITCH", "layer2-vlan", "100"]]
        with self.assertRaisesRegex(ValueError, "existing assignment references"):
            prepare(initial, "library", ["3", "4"], "2")
        with self.assertRaises(ValueError):
            assignment_tuple({"scope-id": 3, "device-function": "ACCESS_SWITCH",
                              "profile-type": "layer2-vlan", "profile-instance": "0100"})

    def test_no_rollback_after_dependency_drift_or_journal_ack_failure(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        sim = Simulator(initial)
        def drift(*args):
            sim.write(*args)
            sim.state["dependencies"]["3"]["roles"]["new"] = {"name": "new"}
        with patch("aruba_central.vlan_change.perform", side_effect=drift):
            result = execute(Mock(), plan, Mock(), reader=sim.read, attempts=1)
        self.assertEqual(result, "manual_recovery_required")
        self.assertEqual(sim.calls, ["delete_local"])
        sim = Simulator(initial)
        journal = Mock()
        def record(event, **kwargs):
            if event == "write_acknowledged":
                raise OSError("journal unavailable")
        journal.record.side_effect = record
        with patch("aruba_central.vlan_change.perform", side_effect=sim.write):
            result = execute(Mock(), plan, journal, reader=sim.read, attempts=1)
        self.assertEqual(result, "manual_recovery_required")
        self.assertEqual(sim.calls, ["delete_local"])


    def test_independent_postcheck_after_manual_change_and_drift(self):
        from aruba_central.vlan_change import postcheck
        initial=state("library")
        plan=prepare(initial,"library",["3","4"],"2")
        sim=Simulator(initial)
        with patch("aruba_central.vlan_change.perform") as write:
            self.assertNotEqual(postcheck(Mock(),plan,reader=sim.read)["status"],"observed_final_state_matches")
            for operation in plan["operations"]:
                sim.write(Mock(),"ACCESS_SWITCH","100",operation)
            report=postcheck(Mock(),plan,reader=sim.read)
            self.assertEqual(report["status"],"observed_final_state_matches")
            self.assertFalse(report["traffic_verified"])
            sim.state["operational"]["3"]["name"]="Unexpected"
            report=postcheck(Mock(),plan,reader=sim.read)
            self.assertEqual(report["status"],"review_required")
            self.assertEqual(report["device_changed_sections"],["operational"])
            write.assert_not_called()


    def test_global_promotion_requires_every_same_function_recipient(self):
        initial=state("promote")
        plan=prepare(initial,"promote",["3","4"],"1")
        self.assertEqual(plan["operations"][0],{"kind":"create_local","scope":"1","body":BODY})
        self.assertFalse(plan["production_qualified"])
        sim=Simulator(initial)
        with patch("aruba_central.vlan_change.perform",side_effect=sim.write):
            self.assertEqual(execute(Mock(),plan,Mock(),reader=sim.read,pause=lambda _:None),"verified_complete")
        initial["memberships"]["5"]={**initial["memberships"]["4"]}
        with self.assertRaisesRegex(ValueError,"additional or missing devices"):
            prepare(initial,"promote",["3","4"],"1")


    def test_unverified_source_restoration_retains_prepared_destination(self):
        initial=state("library")
        plan=prepare(initial,"library",["3","4"],"2")
        sim=Simulator(initial,fail_verification=True)
        def write(*args):
            sim.write(*args)
            op=args[-1]
            if op["kind"]=="create_local" and op["scope"] in ("3","4"):
                # The direct committed body was restored, but the effective
                # source annotation has not propagated. Do not remove Library.
                sim.state["annotations"][op["scope"]]["100"]=INHERITED.copy()
        journal=Mock()
        with patch("aruba_central.vlan_change.perform",side_effect=write):
            result=execute(Mock(),plan,journal,reader=sim.read,attempts=1)
        self.assertEqual(result,"manual_recovery_required")
        self.assertEqual(sim.calls,["create_shared","assign","delete_local","create_local"])
        self.assertIn("100",sim.state["library"])
        self.assertIn(["2","ACCESS_SWITCH","layer2-vlan","100"],sim.state["assignments"])
        self.assertFalse(any(c.args[0]=="restored" for c in journal.record.call_args_list))

    def test_rollback_preparation_is_retained_if_other_original_source_drifts(self):
        initial=state("library")
        plan=prepare(initial,"library",["3","4"],"2")
        sim=Simulator(initial,fail_verification=True)
        def write(*args):
            sim.write(*args)
            op=args[-1]
            if op["kind"]=="create_local" and op["scope"]=="3":
                sim.state["operational"]["4"]["name"]="Drifted"
        with patch("aruba_central.vlan_change.perform",side_effect=write):
            result=execute(Mock(),plan,Mock(),reader=sim.read,attempts=1)
        self.assertEqual(result,"manual_recovery_required")
        self.assertEqual(sim.calls,["create_shared","assign","delete_local","create_local"])
        self.assertIn("100",sim.state["library"])
