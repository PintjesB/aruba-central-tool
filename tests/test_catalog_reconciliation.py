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
    def test_diff_scans_each_signature_set_a_bounded_number_of_times(self):
        from unittest.mock import patch
        from aruba_central.catalog_reconciliation import catalog_signatures

        class CountedSignatures(set):
            iterations = 0

            def __iter__(self):
                self.iterations += 1
                return super().__iter__()

        checked = []

        def observe(catalog):
            signatures, quality = catalog_signatures(catalog)
            counted = CountedSignatures(signatures)
            checked.append(counted)
            return counted, quality

        for size in (20, 200):
            with self.subTest(paths=size):
                before = {"get_requests": [{"method": "GET", "path": f"/network-config/v1/profile-{i}",
                                             "query": ["scope-id"]} for i in range(size)]}
                after = {"get_requests": before["get_requests"] + [
                    {"method": "GET", "path": "/network-config/v1/profile-0", "query": ["view-type"]}]}
                with patch("aruba_central.catalog_reconciliation.catalog_signatures", side_effect=observe):
                    diff = compare_catalogs(before, after)
                self.assertEqual(diff["changed_query_variants"], [{
                    "path": "/network-config/v1/profile-0",
                    "previous_query_variants": [("scope-id",)],
                    "current_query_variants": [("scope-id",), ("view-type",)],
                }])
                self.assertTrue(all(signatures.iterations <= 2 for signatures in checked[-2:]),
                                [signatures.iterations for signatures in checked[-2:]])

    def test_diff_output_order_and_duplicate_quality_are_independent_of_input_order(self):
        import json

        def row(path, keys=(), method="GET"):
            return {"method": method, "path": "/network-config/" + path, "query": list(keys)}

        previous = [
            row("v1/dns/:name", ["scope-id"]), row("v1/dns/{name}", ["effective", "scope-id"]),
            row("v1/legacy"), row("v1/pair/:id/other/:id"), row("v1/dns/{name}", ["scope-id"]),
        ]
        current = [
            row("v1/dns/{name}", ["effective", "scope-id"]), row("v1/dns/{name}", ["effective"]),
            row("v1/new"), row("v1/pair/{a}/other/{b}"), row("v1/dns/{name}", ["effective", "scope-id", "scope-id"]),
            row("v1/not-a-read", method="POST"), row("v1/new", ["PRIVATE-INVALID=KEY"]),
        ]

        diff = compare_catalogs({"get_requests": previous}, {"get_requests": current})
        reordered = compare_catalogs({"get_requests": list(reversed(previous))},
                                     {"get_requests": list(reversed(current))})
        self.assertEqual(json.dumps(diff), json.dumps(reordered))
        self.assertEqual(diff["added_paths"], ["/network-config/v1/new", "/network-config/v1/pair/{a}/other/{b}"])
        self.assertEqual(diff["no_longer_listed_paths"], ["/network-config/v1/legacy", "/network-config/v1/pair/{id}/other/{id}"])
        self.assertEqual(diff["changed_query_variants"], [{
            "path": "/network-config/v1/dns/{name}",
            "previous_query_variants": [("effective", "scope-id"), ("scope-id",)],
            "current_query_variants": [("effective",), ("effective", "scope-id")],
        }])
        self.assertEqual(diff["previous_input_quality"]["duplicate_signatures"], 1)
        self.assertEqual(diff["current_input_quality"]["duplicate_signatures"], 1)
        self.assertEqual(diff["current_input_quality"]["invalid_query"], 1)
        self.assertEqual(diff["selector_change_candidates"], [])
        self.assertFalse(diff["diff_input_qualified"])
        self.assertNotIn("PRIVATE-", json.dumps(diff))

    def test_release_review_preserves_exclusions(self):
        report=release_review()
        rows={r["path"]:r for r in report["paths"]}
        self.assertEqual(rows["/network-config/v1/dap"]["catalog_state"],"not_listed")
        self.assertEqual(rows["/network-config/v1alpha1/device-certificates/{name}"]["disposition"],"vendor_removed_family")
        self.assertEqual(rows["/network-config/v1/cnac-owned-mpsk-reg"]["disposition"],"privacy_excluded_pending_schema_review")
        self.assertFalse(report["complete"])


    def test_release_review_normalizes_each_catalog_once_without_reusing_stale_rows(self):
        from unittest.mock import patch
        from aruba_central.catalog_reconciliation import catalog_signatures, selector_version_candidates, version_candidates

        catalog = {"get_requests": [
            {"method": "GET", "path": "/network-config/v1/roles/:name", "query": ["scope-id"]},
            {"method": "GET", "path": "/network-config/v1alpha1/roles/{name}", "query": ["scope-id"]},
            {"method": "GET", "path": "/network-config/v1alpha1/roles/{id}", "query": []},
        ]}
        with patch("aruba_central.catalog_reconciliation.catalog_signatures", wraps=catalog_signatures) as signatures:
            initial = release_review(catalog)
            self.assertEqual(signatures.call_count, 1)
            catalog["get_requests"].pop(0)
            changed = release_review(catalog)
            self.assertEqual(signatures.call_count, 2)
        self.assertTrue(initial["version_candidates"])
        self.assertTrue(initial["selector_version_candidates"])
        self.assertNotEqual(initial, changed)
        self.assertEqual(changed["version_candidates"], version_candidates(catalog))
        self.assertEqual(changed["selector_version_candidates"], selector_version_candidates(catalog))
        self.assertFalse(changed["safe_to_collect"])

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


    def test_version_candidates_do_not_assume_response_equivalence(self):
        from aruba_central.catalog_reconciliation import version_candidates
        def row(version, resource, keys):
            return {"method":"GET","path":"/network-config/"+version+"/"+resource,"query":keys}
        catalog = {"get_requests": [
            row("v1","dns/:name",["scope-id"]),
            row("v1alpha1","dns/{name}",["scope-id"]),
            row("v1alpha1","dns/{name}",["effective"]),
            row("v1","roles",[]), row("v1alpha1","roles",[]),
            row("v1","hierarchy",["id"]), row("v1alpha1","hierarchy",["type"]),
            row("v1","dns/{id}",["scope-id"])]}
        result = {r["resource"]:r for r in version_candidates(catalog)}
        self.assertEqual(set(result),{"/dns/{name}","/roles","/hierarchy"})
        self.assertEqual(result["/dns/{name}"]["query_relationship"],"shared_and_different_variants")
        self.assertEqual(result["/dns/{name}"]["shared_query_variants"],[["scope-id"]])
        self.assertEqual(result["/roles"]["query_relationship"],"identical_documented_keys")
        self.assertEqual(result["/hierarchy"]["query_relationship"],"no_identical_variant")
        self.assertTrue(all(not r["response_equivalence_verified"] and not r["safe_to_collect"] for r in result.values()))


    def test_selector_change_candidates_preserve_resource_and_repeated_selector_relationships(self):
        from aruba_central.catalog_reconciliation import selector_version_candidates
        def row(path,query=()):
            return {"method":"GET","path":"/network-config/"+path,"query":list(query)}
        a={"get_requests":[row("v1/dns/:name",["scope-id"]),row("v1/pair/:id/other/:id"),
                           row("v1/roles/:name"),row("v1/roles/:role-id")]}
        b={"get_requests":[row("v1/dns/{id}",["scope-id"]),row("v1/pair/{left}/other/{right}"),
                           row("v1/roles/{identifier}"),row("v1alpha1/dns/{name}",["scope-id"])]}
        report=compare_catalogs(a,b)
        candidates={r["route_shape"]:r for r in report["selector_change_candidates"]}
        self.assertEqual(set(candidates),{"/dns/{1}","/roles/{1}"})
        self.assertEqual(candidates["/dns/{1}"]["relationship"],"one_to_one_selector_candidate")
        self.assertEqual(candidates["/roles/{1}"]["relationship"],"ambiguous_selector_candidates")
        self.assertEqual(candidates["/dns/{1}"]["shared_query_variants"],[["scope-id"]])
        self.assertFalse(candidates["/dns/{1}"]["selector_equivalence_verified"])
        cross=selector_version_candidates(b)
        self.assertEqual(len(cross),1)
        self.assertEqual(cross[0]["route_shape"],"/dns/{1}")
        self.assertEqual(cross[0]["relationship"],"one_path_per_version")
        self.assertFalse(cross[0]["safe_to_collect"])
        b["get_requests"].append(row("v1/dns/{other}"))
        self.assertEqual(selector_version_candidates(b)[0]["relationship"],"ambiguous_within_version")


    def test_public_collection_import_never_uses_raw_urls_or_private_fields(self):
        from aruba_central.catalog_reconciliation import import_public_collection
        def request(path,query=None,method="GET"):
            return {"request":{"method":method,"auth":{"token":"private-token"},
                    "url":{"path":path,"raw":"https://private-host/private-token",
                           "query":query or [],"variable":[{"key":"name","value":"private-name"}]},
                    "header":[{"key":"Authorization","value":"private-token"}]},
                    "event":[{"script":{"exec":["private-script"]}}],
                    "response":[{"body":"private-response"}]}
        public={"info":{"schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
                "item":[{"item":[request(["network-config","v1","dns",":name"],
                        [{"key":"scope-id","value":"private-scope"},{"key":"effective","value":"true"},
                         {"key":"excluded","disabled":True,"value":"private-token"}]),
                        request(["network-config","v1","dns","{name}"],
                                [{"key":"effective"},{"key":"scope-id"}]),
                        request(["network-config","v1","dns"],method="POST"),
                        request(["monitoring","v1","devices"])]}]}
        catalog,quality=import_public_collection({"collection":public})
        self.assertEqual(catalog["get_requests"][0],{"method":"GET",
            "path":"/network-config/v1/dns/{name}","query":["effective","scope-id"]})
        self.assertEqual(quality["requests"],4)
        self.assertEqual(quality["non_get"],1)
        self.assertEqual(quality["non_config_get"],1)
        self.assertEqual(quality["duplicate_signatures"],1)
        self.assertEqual(quality["disabled_query_keys"],1)
        self.assertTrue(quality["qualified_input"])
        self.assertNotIn("private",str((catalog,quality)))
        self.assertNotIn("excluded",str(catalog))
        public["item"].append(request(["network-config","v1","dns","private/identity"]))
        public["item"].append(request(["network-config","v1","dns"],[{"key":"token=private-secret"}]))
        public["item"].append({"request":{"method":"GET","url":"https://private-host/private-token"}})
        public["item"].append({"item":"invalid"})
        catalog,quality=import_public_collection(public)
        self.assertEqual(quality["invalid_path"],2)
        self.assertEqual(quality["invalid_query"],1)
        self.assertEqual(quality["invalid_item"],1)
        self.assertFalse(quality["qualified_input"])
        self.assertNotIn("private",str((catalog,quality)))
        with self.assertRaises(ValueError):
            import_public_collection({"item":[]})
