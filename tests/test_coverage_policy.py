import json
import unittest
from pathlib import Path
from aruba_central.central_tool import ALPHA
from aruba_central.coverage_policy import operation_handling, coverage_action, NAC_CAPTURE, NAC_HANDLING
from aruba_central.nac_service_probe import ENDPOINTS


class CoveragePolicyTests(unittest.TestCase):
    def test_pinned_paths_map_to_capture_or_explicit_handling(self):
        from aruba_central.api_coverage import ADDITIONAL_AUDIT_PATHS, bundled_catalog
        from aruba_central.coverage_policy import CAPTURE_MAPPINGS, operation_coverage
        catalog = bundled_catalog()
        requests = [row for row in catalog["get_requests"] if row["method"] == "GET"]
        expected = ({row["path"] for row in requests}
                    | {row["path"] for row in catalog["release_note_collections"]}
                    | ADDITIONAL_AUDIT_PATHS.keys())
        rows = operation_coverage({})["operations"]
        by_path = {row["path"]: row for row in rows}
        self.assertEqual(len(by_path), len(rows))
        self.assertEqual(set(by_path), expected)
        self.assertEqual(sum(row["definitions"] for row in rows), len(requests))
        self.assertTrue(all(row["status"] == "not_recorded" and row["attempted"] is None for row in rows))
        self.assertTrue({row["capture_mapping"] for row in rows} <= CAPTURE_MAPPINGS.keys() - {"unmapped"})
        self.assertEqual(by_path[ALPHA + "/auth-profiles/:auth-profile-id"]["capture_mapping"], "keyed_profile")
        self.assertEqual(by_path[ALPHA + "/cnac-certificate"]["capture_mapping"], "principal_required")

    def test_all_documented_nac_operations_classified(self):
        import aruba_central.coverage_policy as policy
        catalog = json.loads(Path(policy.__file__).with_name("central_api_catalog.json").read_text(encoding="utf-8"))
        paths = {r["path"] for r in catalog["get_requests"] if r["group"] == "Central NAC Service" and r["method"] == "GET"}
        self.assertEqual(paths, {ALPHA + "/" + name for name in NAC_CAPTURE.keys() | ENDPOINTS.keys()})
        self.assertEqual(set(ENDPOINTS.values()), set(NAC_HANDLING))
        row = {"path": ALPHA + "/cnac-job", "status": "not_attempted"}
        self.assertEqual(coverage_action(row), {"handling": "Capture adapter: Bounded NAC job summary", "read_state": "not_attempted"})
        self.assertIn("user principal", operation_handling(ALPHA + "/cnac-certificate"))
        self.assertIn("Excluded", operation_handling(ALPHA + "/cnac-visitor/export"))
        self.assertIn("Path selector required", operation_handling(ALPHA + "/roles/:name"))

    def test_keyed_gap_reasons_do_not_infer_absence(self):
        from aruba_central.coverage_policy import gap_handling, keyed_gap_context
        row = {"path": ALPHA + "/roles/:name", "attempted": 0}
        self.assertIn("not recorded", gap_handling(row, keyed_gap_context({})))
        bundle = {"keyed_profile_details": {"supported_modules": ["roles"], "candidate_reads_by_module": {}}}
        self.assertIn("absence not established", gap_handling(row, keyed_gap_context(bundle)))
        bundle["keyed_profile_details"]["candidate_reads_by_module"]["roles"] = 3
        self.assertIn("3 individual candidates", gap_handling(row, keyed_gap_context(bundle)))
        self.assertNotIn("3 individual candidates", gap_handling({**row, "attempted": 1}, keyed_gap_context(bundle)))
        from aruba_central.filter_presets import selection
        self.assertEqual(selection("assessment", {"mode": "keyed", "module": "roles"}), {"mode": "keyed", "module": "roles"})


    def test_nac_empty_collection_explains_why_keyed_reads_were_not_planned(self):
        from aruba_central.coverage_policy import gap_handling, keyed_gap_context
        row = {"path": ALPHA + "/skins/:skin-id", "attempted": 0}
        empty = {"status": "empty_response", "raw": {}}
        bundle = {"keyed_profile_details": {"supported_modules": ["skins"], "candidate_reads_by_module": {}},
                  "unadapted_profiles": {"skins": {"library": empty,
                      "source_views": [{"committed": empty, "effective": empty}]}}}
        self.assertIn("3 empty collection responses", gap_handling(row, keyed_gap_context(bundle)))
        self.assertIn("absence not established", gap_handling(row, keyed_gap_context(bundle)))
        bundle["unadapted_profiles"]["skins"]["library"] = {"status": "response_received", "raw": {
            "skins": [{"skin-id": "12345678-1234-1234-1234-123456789abc"}]}}
        self.assertIn("1 collection views contain candidate identities", gap_handling(row, keyed_gap_context(bundle)))

    def test_nac_uuid_selectors_are_validated_before_get(self):
        from aruba_central.central_tool import keyed_profile_read
        from unittest.mock import Mock
        for module, key in (("message-providers", "provider-id"), ("skins", "skin-id"), ("overrides", "override-id")):
            client = Mock()
            result = keyed_profile_read(client, module, key, "display-name", {}, None)
            self.assertEqual(result["status"], "invalid_selector")
            client.get.assert_not_called()
            identity = "12345678-1234-1234-1234-123456789abc"
            client.get.return_value = {key: identity}
            result = keyed_profile_read(client, module, key, identity, {}, None)
            client.get.assert_called_once_with(ALPHA + "/" + module + "/" + identity)
            self.assertEqual(result["status"], "identity_observed")


    def test_endpoint_dispositions_keep_policy_and_transport_separate(self):
        from aruba_central.coverage_policy import endpoint_disposition, keyed_gap_context
        context = keyed_gap_context({"keyed_profile_details": {
            "supported_modules": ["roles"], "candidate_reads_by_module": {"roles": 2}}})
        def classify(suffix, **values):
            return endpoint_disposition({"path": ALPHA + "/" + suffix, **values}, context)
        self.assertEqual(classify("roles/:name"), "planned_not_read")
        self.assertEqual(classify("roles/:name", attempted=2, received=1, status="mixed_outcomes"), "mixed_read")
        self.assertEqual(classify("roles/:name", attempted=1, received=0), "failed_read")
        self.assertEqual(classify("roles/:name", attempted=1, received=1), "response_observed")
        self.assertEqual(classify("cnac-named-mpsk-reg", attempted=1, received=1), "privacy_excluded")
        self.assertEqual(classify("cnac-certificate"), "principal_required")
        self.assertEqual(classify("cnac-job/:job-id/status"), "observed_id_required")
        self.assertEqual(classify("cnac-job"), "adapter_available")
        self.assertEqual(classify("hypothetical/:id"), "selector_review")
        self.assertEqual(classify("hypothetical"), "contract_review")
        context["plan"]["candidate_reads_by_module"]["roles"] = 0
        self.assertEqual(classify("roles/:name"), "no_candidates")
        context["plan"]["candidate_reads_by_module"]["roles"] = False
        self.assertEqual(classify("roles/:name"), "plan_unqualified")
        context["plan"] = {}
        self.assertEqual(classify("roles/:name"), "plan_unqualified")

    def test_endpoint_backlog_keeps_every_documented_path(self):
        from aruba_central.coverage_policy import endpoint_disposition, keyed_gap_context, DISPOSITIONS
        from aruba_central.coverage_navigation import endpoint_disposition_summary, coverage_batch
        rows = [{"path": ALPHA + "/roles/:name"}, {"path": ALPHA + "/cnac-visitor"},
                {"path": ALPHA + "/custom-get-api", "attempted": 1, "received": 0}]
        context = keyed_gap_context({})
        for row in rows:
            row["disposition"] = endpoint_disposition(row, context)
            self.assertIn(row["disposition"], DISPOSITIONS)
        query = {"coverage_table": "operations", "coverage_q": "disposition:privacy_excluded"}
        html = endpoint_disposition_summary("/test/", "config-audit-example.json", rows, query, DISPOSITIONS)
        self.assertIn("<strong>3</strong><span>All documented paths</span>", html)
        self.assertIn('aria-current="true"', html)
        self.assertIn("coverage_q=disposition%3Aprivacy_excluded", html)
        batch, _ = coverage_batch("/test/", "config-audit-example.json", query, "operations", rows,
                                  lambda row: row["path"] + " disposition:" + row["disposition"])
        self.assertEqual(batch, [rows[1]])


    def test_legacy_scope_paths_have_current_api_evidence_not_equivalence(self):
        from aruba_central.coverage_policy import endpoint_disposition, keyed_gap_context, gap_handling, SCOPE_ALTERNATES
        for old, current in SCOPE_ALTERNATES.items():
            row = {"path": old, "attempted": 0, "received": 0}
            self.assertEqual(endpoint_disposition(row, keyed_gap_context({})), "alternate_unqualified")
            evidence = {"path": current, "attempted": 2, "received": 1}
            bundle = {"api_read_coverage": {"operations": [row, evidence]}}
            context = keyed_gap_context(bundle)
            self.assertEqual(endpoint_disposition(row, context), "alternate_observed")
            self.assertIn("equivalence unverified", gap_handling(row, context))
            self.assertIn(current, gap_handling(row, context))
            self.assertEqual(endpoint_disposition({**row, "attempted": 1}, context), "failed_read")
            for rows in ([evidence, evidence], [{**evidence, "received": True}], [{**evidence, "received": 3}]):
                self.assertEqual(endpoint_disposition(row, keyed_gap_context(
                    {"api_read_coverage": {"operations": rows}})), "alternate_unqualified")


    def test_release_lifecycle_dispositions_preserve_historical_read_evidence(self):
        from aruba_central.coverage_policy import endpoint_disposition, keyed_gap_context, gap_handling
        context=keyed_gap_context({})
        for suffix in ("device-certificates","device-certificates/:name","certificate-rcp","certificate-rcp/{name}"):
            row={"path":ALPHA+"/"+suffix,"attempted":2,"received":2,"status":"response_received"}
            self.assertEqual(endpoint_disposition(row,context),"vendor_removed")
            self.assertIn("historical responses are not current support",gap_handling(row,context))
            self.assertEqual(row["received"],2)
        row={"path":"/network-config/v1/cnac-owned-mpsk-reg/{id}","attempted":0}
        self.assertEqual(endpoint_disposition(row,context),"privacy_excluded")
        self.assertIn("Privacy excluded pending schema review",gap_handling(row,context))
        row={"path":ALPHA+"/roles/:name","attempted":1,"received":1}
        self.assertEqual(endpoint_disposition(row,context),"response_observed")


    def test_non_nac_raw_candidates_are_not_reported_as_no_candidates(self):
        from aruba_central.coverage_policy import endpoint_disposition, keyed_gap_context, gap_handling
        row = {"path": ALPHA + "/roles/:name", "attempted": 0}
        bundle = {"keyed_profile_details": {"supported_modules": ["roles"], "candidate_reads_by_module": {}},
                  "unadapted_profiles": {"roles": {"library": {"status": "response_received",
                       "raw": {"roles": [{"name": "PRIVATE-ROLE"}]}}}}}
        context = keyed_gap_context(bundle)
        self.assertEqual(endpoint_disposition(row, context), "planned_not_read")
        self.assertIn("1 collection views contain candidate identities", gap_handling(row, context))
        self.assertNotIn("PRIVATE-ROLE", gap_handling(row, context))
        bundle["unadapted_profiles"]["roles"]["library"] = {"status": "empty_response", "raw": {}}
        self.assertEqual(endpoint_disposition(row, keyed_gap_context(bundle)), "no_candidates")
        self.assertIn("absence not established", gap_handling(row, keyed_gap_context(bundle)))
