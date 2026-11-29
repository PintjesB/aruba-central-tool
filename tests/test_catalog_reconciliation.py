import unittest
from aruba_central.catalog_reconciliation import compare_catalogs,release_review

class CatalogReconciliationTests(unittest.TestCase):
    def test_diff_distinguishes_versions_and_query_variants_without_request_values(self):
        def record(path,query,method="GET"):
            return {"method":method,"path":path,"query":query,"authorization":"private","script":"private"}
        a={"get_requests":[record("/network-config/v1alpha1/dns/:name",["scope-id"]),record("/network-config/v1alpha1/old",[])]}
        b={"get_requests":[record("/network-config/v1alpha1/dns/{name}",["scope-id","effective"]),
            record("/network-config/v1/dns/{name}",[]),record("/network-config/v1/write",[],"POST"),
            record("https://example.com/private",[])]}
        report=compare_catalogs(a,b)
        self.assertEqual(report["added_paths"],["/network-config/v1/dns/{name}"])
        self.assertEqual(report["no_longer_listed_paths"],["/network-config/v1alpha1/old"])
        self.assertEqual(len(report["changed_query_variants"]),1)
        self.assertNotIn("private",str(report))
        self.assertFalse(report["safe_to_collect"])
    def test_release_review_preserves_exclusions(self):
        report=release_review()
        rows={r["path"]:r for r in report["paths"]}
        self.assertEqual(rows["/network-config/v1/dap"]["catalog_state"],"not_listed")
        self.assertEqual(rows["/network-config/v1alpha1/device-certificates/{name}"]["disposition"],"vendor_removed_family")
        self.assertEqual(rows["/network-config/v1/cnac-owned-mpsk-reg"]["disposition"],"privacy_excluded_pending_schema_review")
        self.assertFalse(report["complete"])


    def test_input_quality_exposes_rejected_rows_without_leaking_values(self):
        good = {"method": "GET", "path": "/network-config/v1/dns", "query": ["scope-id"]}
        candidate = {"get_requests": [good, dict(good),
            {"method": "POST", "path": "/network-config/v1/write"},
            {"method": "GET", "path": "https://example.com/private-token"},
            {"method": "GET", "path": good["path"], "query": ["token=private-token"]},
            None]}
        report = compare_catalogs({"get_requests": [good]}, candidate)
        quality = report["current_input_quality"]
        self.assertEqual(quality["rows"], 6)
        self.assertEqual(quality["accepted_rows"], 2)
        self.assertEqual(quality["duplicate_signatures"], 1)
        self.assertEqual(quality["unique_signatures"], 1)
        self.assertEqual(quality["non_get"], 1)
        self.assertEqual(quality["invalid_record"], 1)
        self.assertEqual(quality["invalid_path"], 1)
        self.assertEqual(quality["invalid_query"], 1)
        self.assertFalse(report["diff_input_qualified"])
        self.assertFalse(report["safe_to_collect"])
        self.assertNotIn("private-token", str(report))
        self.assertTrue(compare_catalogs({"get_requests": [good]},
                         {"get_requests": [good, dict(good)]})["diff_input_qualified"])
        self.assertFalse(compare_catalogs({"get_requests": [good]},
                         {"get_requests": []})["diff_input_qualified"])
