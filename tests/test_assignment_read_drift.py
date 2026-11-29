import unittest
from copy import deepcopy
from aruba_central.plan_preflight import assignment_evidence

class AssignmentReadDriftTests(unittest.TestCase):
    def test_duplicate_rows_and_keyed_payload_changes_are_visible(self):
        row={"scope-id":"3","device-function":"ACCESS_SWITCH","profile-type":"roles","profile-instance":"r"}
        a={"library":{"assignments":{"rows":[row]}},"keyed_assignment_details":{"records":[{"selector":row,"status":"identity_observed","body":{"version":1}}]}}
        b=deepcopy(a)
        b["keyed_assignment_details"]["records"][0]["body"]["version"]=2
        self.assertNotEqual(assignment_evidence(a,"roles","r"),assignment_evidence(b,"roles","r"))
        b=deepcopy(a)
        b["library"]["assignments"]["rows"].append(row)
        self.assertNotEqual(assignment_evidence(a,"roles","r"),assignment_evidence(b,"roles","r"))
