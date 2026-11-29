import unittest
from test_consolidation import fixture
from aruba_central.config_audit_rules import audit_rule

class ConfigAuditRuleTests(unittest.TestCase):
    def test_typed_rules_distinguish_false_missing_and_unknown_views(self):
        data=fixture()
        report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20)
        self.assertEqual(report["counts"]["matches_rule"],2)
        self.assertEqual(report["coverage"]["empty_object"],1)
        report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","missing","equals",False)
        self.assertTrue(all(r["status"]=="field_unavailable" for r in report["rows"]))
        self.assertFalse(report["safe_to_apply"])
        with self.assertRaises(ValueError):audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","execute")
