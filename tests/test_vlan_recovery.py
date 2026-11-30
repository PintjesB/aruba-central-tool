import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aruba_central.vlan_change import prepare, transition, inverse, execute
from aruba_central.vlan_recovery import replay_journal, read_journal, recovery_report
from test_vlan_change import state, Simulator


class LabVlanRecoveryTests(unittest.TestCase):
    def test_uncertain_pending_write_has_two_candidates_without_retries(self):
        initial = state("remove")
        plan = prepare(initial, "remove", ["3", "4"])
        op = plan["operations"][0]
        replay = replay_journal([{"status": "prepared", "plan": plan},
                                 {"status": "write_pending", "operation": op},
                                 {"status": "uncertain_write", "operation": op}])
        before = recovery_report(replay, current=initial, live_requested=True)
        after = recovery_report(replay, current=transition(initial, op), live_requested=True)
        self.assertIn("original_baseline", before["matching_direct_state_candidates"])
        self.assertIn("if_pending_operation_applied", after["matching_direct_state_candidates"])
        self.assertTrue(after["pending_operation_uncertain"])
        self.assertFalse(after["write_authorized"])
        self.assertEqual(after["central_mutations"], 0)

    def test_real_simulated_complete_and_restored_journals_reconstruct(self):
        for fail in (False, True):
            initial = state("library")
            plan = prepare(initial, "library", ["3", "4"], "2")
            sim = Simulator(initial, fail_verification=fail)
            journal = Mock()
            with patch("aruba_central.vlan_change.perform", side_effect=sim.write):
                outcome = execute(Mock(), plan, journal, reader=sim.read, attempts=1)
            records = [{"status": call.args[0], **call.kwargs} for call in journal.record.call_args_list]
            replay = replay_journal(records)
            report = recovery_report(replay, current=sim.state, live_requested=True)
            self.assertEqual(report["journal_status"], outcome)
            self.assertIn("acknowledged_state", report["matching_direct_state_candidates"])
            self.assertTrue(report["observed_device_baseline_matches"])
            self.assertFalse(report["safe_to_apply"])

    def test_reject_wrong_operation_and_preserve_truncated_record(self):
        plan = prepare(state("remove"), "remove", ["3", "4"])
        op = plan["operations"][0]
        prepared = {"status": "prepared", "plan": plan}
        with self.assertRaises(ValueError):
            replay_journal([prepared, {"status": "write_pending", "operation": plan["operations"][1]}])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.jsonl"
            path.write_text(json.dumps(prepared) + "\n" +
                            json.dumps({"status": "write_pending", "operation": op}) + "\n" +
                            '{"status":"write_acknowledged"', encoding="utf-8")
            report = recovery_report(read_journal(path))
            self.assertEqual(report["journal_status"], "truncated_record")
            self.assertTrue(report["pending_operation_uncertain"])
            self.assertFalse(report["write_authorized"])


    def test_anonymous_terminal_acceptance_requires_fresh_evidence_and_does_not_claim_isolation(self):
        from aruba_central.vlan_recovery import anonymous_lab_acceptance
        for fail in (False,True):
            initial=state("library")
            plan=prepare(initial,"library",["3","4"],"2")
            sim=Simulator(initial,fail_verification=fail)
            journal=Mock()
            with patch("aruba_central.vlan_change.perform",side_effect=sim.write):
                execute(Mock(),plan,journal,reader=sim.read,attempts=1)
            replay=replay_journal([{"status":c.args[0],**c.kwargs} for c in journal.record.call_args_list])
            self.assertEqual(anonymous_lab_acceptance(replay)["fresh_terminal_state"],"not_requested")
            result=anonymous_lab_acceptance(replay,current=sim.state,live_requested=True)
            self.assertEqual(result["fresh_terminal_state"],"observed_baseline_restored" if fail else "observed_final_state_matches")
            self.assertFalse(result["isolated_lab_environment_verified"])
            self.assertFalse(result["traffic_verified"])
            self.assertNotIn("plan_sha256",result)
            self.assertEqual(result["central_mutations"],0)
            drift=copy.deepcopy(sim.state)
            drift["local"]["3"]["999"]={"name":"unexpected"}
            self.assertEqual(anonymous_lab_acceptance(replay,current=drift,live_requested=True)["fresh_terminal_state"],"review_required")
