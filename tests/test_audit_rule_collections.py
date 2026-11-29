import unittest
from copy import deepcopy
from test_consolidation import fixture
from aruba_central.audit_rule_collections import evaluate_collection,validate_collection
from aruba_central.audit_rule_collection_view import EXAMPLE

class AuditCollectionTests(unittest.TestCase):
    def test_bounded_reusable_collection_and_unknown_context(self):
        doc=deepcopy(EXAMPLE)
        doc["rules"] += [{**doc["rules"][0],"name":"Other","module":"unknown"}]
        result=evaluate_collection(fixture(),doc,row_limit=1)
        self.assertEqual(result["rule_states"],{"truncated":1,"context_unavailable":1})
        self.assertEqual(len(result["rules"][0]["rows"]),1)
        self.assertFalse(result["safe_to_apply"])
        doc["rules"][0]["operator"]="execute"
        with self.assertRaises(ValueError):validate_collection(doc)
