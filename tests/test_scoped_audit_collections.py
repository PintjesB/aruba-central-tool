import unittest
from copy import deepcopy
from test_consolidation import fixture
from aruba_central.audit_rule_collection_view import EXAMPLE
from aruba_central.audit_rule_collections import evaluate_collection,validate_collection

class ScopedAuditCollectionsTests(unittest.TestCase):
    def test_scope_and_identity_restrict_each_rule_independently(self):
        bundle=fixture()
        document=deepcopy(EXAMPLE)
        generic=document["rules"][0]
        document["rules"] += [{**generic,"name":"One device","scope":"3","identity":"20"},
                              {**generic,"name":"Missing scope","scope":"unknown"},
                              {**generic,"name":"Only VLAN 30","identity":"30"}]
        report=evaluate_collection(bundle,document)
        by_name={r["name"]:r for r in report["rules"]}
        self.assertEqual(by_name["One device"]["selected_devices"],1)
        self.assertEqual([(r["scope"],r["identity"]) for r in by_name["One device"]["rows"]],[("3","20")])
        self.assertEqual(by_name["Missing scope"]["state"],"context_unavailable")
        self.assertTrue(all(r["identity"]=="30" for r in by_name["Only VLAN 30"]["rows"]))
        self.assertFalse(report["safe_to_apply"])
        document["rules"][1]["scope"]=[]
        with self.assertRaises(ValueError):validate_collection(document)
