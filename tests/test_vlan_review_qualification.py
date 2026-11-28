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
