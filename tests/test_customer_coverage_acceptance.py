import unittest
from aruba_central.customer_coverage_acceptance import coverage_acceptance


class CustomerCoverageAcceptanceTests(unittest.TestCase):
    def report(self):
        return {"schema": 1, "kind": "anonymous_input_qualification", "central_mutations": 0,
                "saved_structured_qualification": {"rows": [
                    {"persona": "ACCESS_SWITCH", "module": "system-info", "scope_kind": "device",
                     "view": "local", "expected": 61, "parsed_uncounted": 59, "partial_collection": 2},
                    {"persona": "Library", "module": "dns", "scope_kind": "library", "view": "library",
                     "expected": 1, "empty_unqualified": 1},
                    {"persona": "Library", "module": "ethernet-interfaces", "scope_kind": "library",
                     "view": "library", "expected": 0, "unexpected_observations": 1}]}}
    def test_accounting_prioritizes_concrete_gaps_without_claiming_completeness(self):
        result = coverage_acceptance(self.report())
        self.assertTrue(result["accounting_reconciled"])
        self.assertEqual(result["totals"]["expected"], 62)
        self.assertEqual(result["adapter_priorities"][0]["module"], "system-info")
        self.assertFalse(result["capture_freshness_verified"])
        self.assertFalse(result["complete"])
        self.assertFalse(result["safe_to_apply"])
    def test_inconsistent_or_duplicate_counts_fail_closed(self):
        for mutation in ("count", "duplicate", "private", "writes"):
            report = self.report()
            rows = report["saved_structured_qualification"]["rows"]
            if mutation == "count":
                rows[0]["expected"] = 60
            elif mutation == "duplicate":
                rows.append(dict(rows[0]))
            elif mutation == "private":
                rows[0]["module"] = "PRIVATE-NAME"
            else:
                report["central_mutations"] = 1
            with self.assertRaises(ValueError):
                coverage_acceptance(report)
