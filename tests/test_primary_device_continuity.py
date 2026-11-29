import unittest
from copy import deepcopy
from aruba_central.remediation_review import same_device
from aruba_central.configuration_history import configuration_drift

class PrimaryContinuityTests(unittest.TestCase):
    def test_same_serial_under_two_scope_ids_is_unverified(self):
        a={"region":"https://example.invalid","inventory":[{"inventory":{"serial":"S"}}],
           "results":{"ACCESS_SWITCH":{"scopes":[{"id":"g","kind":"global"},{"id":"1","kind":"device","metadata":{"serial":"S"}}],"modules":{}}}}
        b=deepcopy(a)
        self.assertTrue(same_device(a,b,"ACCESS_SWITCH","1"))
        b["results"]["ACCESS_SWITCH"]["scopes"].append({"id":"2","kind":"device","metadata":{"serial":"S"}})
        self.assertFalse(same_device(a,b,"ACCESS_SWITCH","1"))
        report=configuration_drift(a,b,confirmed=True)
        self.assertTrue(any(r["scope"]=="1" and r["status"]=="scope_identity_unverified" for r in report["records"]))
