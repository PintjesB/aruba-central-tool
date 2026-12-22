import json
import unittest
from aruba_central.coverage_diagnostics import diagnostics


class DiagnosticsTests(unittest.TestCase):
    def test_compare_coverage_matches_exact_selectors_without_exporting_values(self):
        from copy import deepcopy
        from aruba_central.coverage_diagnostics import compare_coverage
        old = {"schema": 1, "kind": "configuration_audit", "region": "PRIVATE-REGION",
               "collection_strategy": "deep",
               "results": {"ACCESS_SWITCH": {"modules": {"dns": {"scope_results": [
                   {"scope": "PRIVATE-1", "local_view": {"status": "list_parsed", "count_confirmed": True},
                    "effective_view": {"status": "list_parsed", "count_confirmed": True}},
                   {"scope": "PRIVATE-2", "local_view": {"status": "list_parsed"},
                    "effective_view": {"status": "list_parsed"}}
               ]}}}},
               "keyed_profile_details": {"profiles": {"ACCESS_SWITCH": {"PRIVATE-1": {
                   "dns": {"PRIVATE-NAME": {"effective": {"status": "identity_observed"}}}
               }}}}}
        new = deepcopy(old)
        scopes = new["results"]["ACCESS_SWITCH"]["modules"]["dns"]["scope_results"]
        scopes[0]["effective_view"] = {"status": "read_failed"}
        scopes[1]["scope"] = "PRIVATE-3"
        new["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"]["PRIVATE-1"]["dns"]["PRIVATE-NAME"]["effective"] = {
            "status": "collection_only_sampled"}
        report = compare_coverage(old, new)
        structured = report["selectors"]["structured"]
        self.assertEqual(structured["matched"], 2)
        self.assertEqual(structured["previous_only"], 2)
        self.assertEqual(structured["current_only"], 2)
        self.assertEqual(structured["previous_positive_now_missing"], 2)
        self.assertEqual(structured["previous_positive_now_unqualified"], 1)
        self.assertEqual(structured["previous_count_confirmed_now_unqualified"], 1)
        self.assertEqual(report["selectors"]["keyed"]["direct_to_sampled"], 1)
        self.assertTrue(report["same_region"])
        self.assertFalse(report["complete"])
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_supplemental_exact_reuse_is_counted_separately(self):
        bundle = {"schema": 1, "kind": "configuration_audit", "unadapted_profiles": {
            "dns": {"library": {"reused_exact_collection": True},
                    "source_views": [{"committed": {"reused_exact_collection": True},
                                      "effective": {"raw": {"PRIVATE": True}}}]}}}
        report = diagnostics(bundle)
        self.assertEqual(report["collection_performance"]["supplemental_exact_reuse"],
                         [{"module": "dns", "scope_views": 1, "library_view": True}])
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_effective_projection_requires_count_and_source_evidence(self):
        from aruba_central.coverage_diagnostics import committed_effective_projection_evidence
        a = {"name": "PRIVATE-NAME", "value": 1}
        annotated = {**a, "@": {"aruba-annotation:object_type": "LOCAL",
                               "aruba-annotation:inherited": False}}
        inherited = {"name": "PRIVATE-INHERITED", "@": {"aruba-annotation:object_type": "SHARED",
                                                       "aruba-annotation:inherited": True}}
        def view(rows, local, status="list_parsed"):
            return {"status": status, "raw": {"profiles": rows, "metadata": {
                "total": len(rows), "count_objects_in_module": {"LOCAL": local, "ANY": len(rows)}}}}
        def scope(i, committed, effective):
            return {"scope": str(i), "scope_kind": "device", "local_view": committed,
                    "effective_view": effective}
        bundle = {"results": {"ACCESS_SWITCH": {"modules": {"dns": {"scope_results": [
            scope(1, view([a], 1), view([annotated, inherited], 1)),
            scope(2, view([a], 1), view([annotated, inherited], 0)),
            scope(3, view([a], 1), view([a], 1)),
            scope(4, view([{"name": "PRIVATE-NAME", "value": 2}], 1), view([annotated], 1)),
            scope(5, {"status": "empty_object", "raw": {}}, {"status": "empty_object", "raw": {}})
        ]}}}}}
        result = committed_effective_projection_evidence(bundle, {"dns"})
        row = result["groups"][0]
        self.assertEqual(row["pairs"], 5)
        self.assertEqual(row["local_projection_matches"], 1)
        self.assertEqual(row["local_projection_positive"], 1)
        self.assertEqual(row["effective_local_count_disagrees"], 1)
        self.assertEqual(row["source_annotations_missing"], 1)
        self.assertEqual(row["local_projection_differs"], 1)
        self.assertEqual(row["both_empty_unqualified"], 1)
        self.assertFalse(result["projection_qualified"])
        self.assertNotIn("PRIVATE", json.dumps(result))

    @staticmethod
    def _recovered_projection(rejected_value, committed_value, effective_value, *, adjust=None,
                              committed_source=None, effective_source=None, effective_extras=()):
        """Generate saved views through the real readers using three synthetic GET bodies."""
        from copy import deepcopy
        from aruba_central.central_tool import read_module_view, recover_local_view

        def raw(value, counts, *, annotate=True, source=None, extras=()):
            record = {"name": "PRIVATE-RECONCILED-PROFILE", "value": value}
            if annotate:
                record["@"] = {"aruba-annotation:object_type": "LOCAL",
                               "aruba-annotation:inherited": False,
                               **{"aruba-annotation:" + key: item for key, item in (source or {}).items()}}
            rows = [record, *extras]
            return {"profiles": rows, "metadata": {
                "total": len(rows), "count": len(rows), "count_objects_in_module": counts}}

        class FixtureReader:
            def __init__(self):
                self.responses = iter([
                    raw(rejected_value, {"LOCAL": None}, annotate=False),
                    raw(effective_value, {"ANY": 1 + len(effective_extras), "LOCAL": 1},
                        source=effective_source, extras=effective_extras),
                    raw(committed_value, {"ANY": 1, "LOCAL": 1}, source=committed_source),
                ])

            def get(self, *_args, **_params):
                return next(self.responses)

        client = FixtureReader()
        original = read_module_view(client, "dns", "name", {"object-type": "LOCAL"})
        effective = read_module_view(client, "dns", "name", {})
        committed = recover_local_view(client, "dns", "name", {}, original, effective)
        if adjust:
            adjust(committed)
        bundle = {"schema": 1, "kind": "configuration_audit", "results": {
            "ACCESS_SWITCH": {"modules": {"dns": {"scope_results": [{
                "scope": "12", "scope_kind": "device", "local_view": committed,
                "effective_view": effective,
            }]}}}}}
        unchanged = deepcopy(bundle)
        report = diagnostics(bundle)["committed_effective_projection"]
        return original, report, bundle == unchanged

    def test_projection_uses_recovered_committed_records_not_rejected_local_body(self):
        for rejected, committed, effective, expected in (
                (1, 2, 1, "local_projection_differs"),
                (1, 2, 2, "local_projection_matches")):
            with self.subTest(expected=expected):
                source, report, unchanged = self._recovered_projection(rejected, committed, effective)
                self.assertEqual(source["status"], "count_mismatch")
                row, = report["groups"]
                self.assertEqual(row.get(expected, 0), 1)
                opposite = "local_projection_matches" if expected.endswith("differs") else "local_projection_differs"
                self.assertNotIn(opposite, row)
                self.assertNotIn("identical_full_records", row)
                self.assertFalse(report["projection_qualified"])
                self.assertTrue(unchanged)
                self.assertNotIn("PRIVATE-RECONCILED-PROFILE", json.dumps(report))

    def test_projection_does_not_fall_back_to_rejected_local_if_alternate_unqualified(self):
        for label, change in (
                ("missing raw", lambda v: v.pop("alternate_raw")),
                ("missing evidence", lambda v: v.pop("alternate_evidence")),
                ("failed page", lambda v: v["alternate_evidence"].update(pagination_status="request_failed")),
                ("uncounted exhaustion", lambda v: v["alternate_evidence"].update(pagination_status="pagination_exhausted")),
                ("http error", lambda v: v["alternate_evidence"].update(http_error=500)),
                ("status", lambda v: v["alternate_evidence"].update(status="read_failed")),
                ("unconfirmed", lambda v: v["alternate_evidence"].update(count_confirmed=False)),
                ("bad provenance", lambda v: v["alternate_raw"]["profiles"][0].pop("@"))):
            with self.subTest(label=label):
                _, report, _ = self._recovered_projection(1, 2, 1, adjust=change)
                row, = report["groups"]
                self.assertEqual(row.get("unqualified_pair", 0), 1)
                self.assertNotIn("count_qualified_pair", row)
                self.assertNotIn("local_projection_matches", row)
                self.assertNotIn("local_projection_differs", row)

    def test_projection_quarantines_explicit_wrong_local_origin_on_either_side(self):
        for side in ("committed_source", "effective_source"):
            for key, value in (("scope_id", 99), ("device_function", "CAMPUS_AP"),
                               ("scope_id", None), ("scope_id", True), ("device_function", None)):
                with self.subTest(side=side, key=key, value=value):
                    _, report, unchanged = self._recovered_projection(
                        1, 2, 2, **{side: {key: value}})
                    row, = report["groups"]
                    self.assertEqual(row.get("unqualified_pair", 0), 1)
                    self.assertNotIn("count_qualified_pair", row)
                    self.assertNotIn("local_projection_matches", row)
                    self.assertNotIn("local_projection_differs", row)
                    self.assertTrue(unchanged)

    def test_projection_accepts_exact_local_origin_alongside_shared_and_inherited_origins(self):
        def include_foreign_non_local(committed):
            alternate = committed["alternate_raw"]
            alternate["profiles"].append({"name": "PRIVATE-SHARED", "@": {
                "aruba-annotation:object_type": "SHARED", "aruba-annotation:inherited": False,
                "aruba-annotation:scope_id": "99", "aruba-annotation:device_function": "CAMPUS_AP"}})
            alternate["metadata"].update(total=2, count=2,
                                         count_objects_in_module={"ANY": 2, "LOCAL": 1})

        inherited = {"name": "PRIVATE-INHERITED", "@": {
            "aruba-annotation:object_type": "LOCAL", "aruba-annotation:inherited": True,
            "aruba-annotation:scope_id": 99, "aruba-annotation:device_function": "CAMPUS_AP"}}
        _, report, unchanged = self._recovered_projection(
            1, 2, 2, committed_source={"scope_id": 12, "device_function": "ACCESS_SWITCH"},
            effective_source={"scope_id": "12", "device_function": "ACCESS_SWITCH"},
            effective_extras=(inherited,), adjust=include_foreign_non_local)
        row, = report["groups"]
        self.assertEqual(row["local_projection_matches"], 1)
        self.assertEqual(row["recovered_committed_pairs"], 1)
        self.assertNotIn("identical_full_records", row)
        self.assertNotIn("PRIVATE-", json.dumps(report))
        self.assertTrue(unchanged)

    def test_supplemental_footprint_counts_scope_kind_and_selector_without_leaking_values(self):
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "results": {"ACCESS_SWITCH": {"scopes": [{"id": "PRIVATE-A", "kind": "device"},
                                                         {"id": "PRIVATE-B", "kind": "group"}]}},
                  "unadapted_profiles": {"dns": {"source_views": [
                      {"scope": "PRIVATE-A", "persona": "ALL_DEVICE_FUNCTIONS",
                       "committed": {"status": "empty_response", "raw": {}},
                       "effective": {"status": "response_received", "raw": {"dns": [{"name": "PRIVATE-PROFILE"}]},
                                     "reused_exact_collection": True}},
                      {"scope": "PRIVATE-B", "persona": "ACCESS_SWITCH",
                       "committed": {"status": "request_rejected", "http_error": 400},
                       "effective": {"status": "response_received", "raw": {"dns": [], "metadata": {"total": 0}},
                                     "collection_count_verified": True}},
                      {"scope": "PRIVATE-C", "persona": "PRIVATE-FUNCTION",
                       "committed": {"status": "partial_response", "raw": {"dns": [{"name": "PRIVATE-PROFILE"}]},
                                     "pagination_status": "request_failed", "raw_pages": [{}]},
                       "effective": {"status": "response_received", "raw": {"metadata": {"count": 0}}}}
                  ]}}}
        rows = diagnostics(bundle)["supplemental_survey_footprint"]
        by_kind = {r["scope_kind"]: r for r in rows}
        self.assertEqual(by_kind["device"]["empty_object"], 1)
        self.assertEqual(by_kind["device"]["positive_uncounted"], 1)
        self.assertEqual(by_kind["device"]["reused_views"], 1)
        self.assertEqual(by_kind["device"]["selector"], "unfiltered")
        self.assertEqual(by_kind["group"]["http_400"], 1)
        self.assertEqual(by_kind["group"]["counted_empty"], 1)
        self.assertEqual(by_kind["unknown"]["pagination_failures"], 1)
        self.assertEqual(by_kind["unknown"]["metadata_or_empty_collection"], 1)
        self.assertEqual(sum(r["views"] for r in rows), 6)
        self.assertNotIn("PRIVATE", json.dumps(rows))

    def test_no_customer_values_in_diagnostics(self):
        private = "CUSTOMER-PRIVATE-IDENTITY"
        bundle = {
            "schema": 1, "kind": "configuration_audit", "region": private,
            "inventory": [{"serial": private}],
            "results": {"ACCESS_SWITCH": {"modules": {"layer2-vlan": {"scope_results": [{
                "scope": private, "scope_kind": "device",
                "local_view": {"status": "list_parsed", "count_confirmed": True,
                               "profiles": {private: {"name": private}}},
                "effective_view": {"status": private, "raw": {private: private}},
            }]}}}},
            "api_read_coverage": {"operations": [
                {"path": "/network-config/v1alpha1/layer2-vlan", "attempted": 1, "received": 1,
                 "outcomes": {"response_received": 1, private: 2}},
                {"path": "/" + private, "attempted": 1},
            ]},
            "unadapted_profiles": {private: {"scope_read_outcomes": {private: 1}}},
            "nac_registrations": {"status": "count_confirmed", "rows": [{"id": private}],
                                  "count_confirmed": True},
        }
        result = diagnostics(bundle)
        self.assertNotIn(private, json.dumps(result))
        self.assertEqual(len(result["scoped_views"]), 2)
        self.assertEqual(result["nac"]["mac-registrations"]["records"], 1)
        self.assertEqual(result["nac"]["mac-registrations"]["status"], "count_confirmed")
        self.assertEqual(len(result["attempted_operations"]), 1)
        self.assertFalse(result["complete"])


    def test_keyed_identity_shapes_without_leaking_identity(self):
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "keyed_profile_details": {"profiles": {"ACCESS_SWITCH": {"PRIVATE-SCOPE": {
                      "ethernet-interfaces": {"1/1/24": {"local": {"status": "invalid_selector"},
                                                       "effective": {"status": "invalid_selector"}}},
                      "dns": {"PRIVATE-NAME": {"local": {"status": "schema_unresolved"}}}
                  }}}}, "unadapted_profiles": {"dns": {"scope_read_outcomes": {"empty_response": 2}}}}
        report = diagnostics(bundle)
        self.assertEqual(report["invalid_selector_shapes"],
                         [{"module": "ethernet-interfaces", "shape": "numeric_port", "reads": 2}])
        self.assertEqual(len(report["keyed_read_outcomes"]), 3)
        self.assertEqual(report["raw_scope_outcomes"], [{"module": "dns", "status": "empty_response", "views": 2}])
        self.assertEqual(report["nac"]["mac-registrations"]["status"], "not_collected")
        for value in ("PRIVATE-SCOPE", "PRIVATE-NAME", "1/1/24"):
            self.assertNotIn(value, json.dumps(report))


    def test_operation_gap_inventory_reconciles_catalog(self):
        bundle = {"schema": 1, "kind": "configuration_audit", "api_read_coverage": {
            "operations": [{"path": "/network-config/v1alpha1/layer2-vlan",
                            "attempted": 1, "received": 1}]}}
        report = diagnostics(bundle)
        gaps = report["unattempted_operations"]
        groups = report["operation_groups"].values()
        self.assertEqual(len(gaps) + len(report["attempted_operations"]), report["catalog_operations"])
        self.assertEqual(sum(g["documented"] for g in groups), report["catalog_operations"])
        self.assertEqual(sum(g["not_attempted"] for g in groups), len(gaps))
        self.assertEqual(sum(g["attempted"] for g in groups), 1)
        self.assertTrue(any(row["selector_required"] for row in gaps))
        self.assertNotIn("/network-config/v1alpha1/layer2-vlan", {row["path"] for row in gaps})


    def test_raw_shapes_distinguish_metadata_from_profile_records(self):
        private = "PRIVATE-VALUE"
        bundle = {"schema": 1, "kind": "configuration_audit", "unadapted_profiles": {
            "lldp": {"library": {"raw": {"metadata": {"count": 2}}},
                     "source_views": [{"committed": {"raw": {"private-envelope": [
                         {"name": private}, {"name": "another"}, {"unrecognized": private}]}},
                                       "effective": {"raw": {"private-envelope": []}}}]}}}
        report = diagnostics(bundle)
        shapes = {r["shape"]: r for r in report["raw_profile_shapes"]}
        self.assertEqual(shapes["record_list"]["records"], 3)
        self.assertEqual(shapes["record_list"]["records_with_documented_key"], 2)
        self.assertEqual(shapes["metadata_only"]["records"], 0)
        self.assertEqual(shapes["empty_list"]["records"], 0)
        self.assertNotIn(private, json.dumps(report))
        self.assertNotIn("private-envelope", json.dumps(report))


    def test_specialized_read_outcomes_are_anonymous(self):
        private = "PRIVATE-RESOURCE-IDENTITY"
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "scope_hierarchy_evidence": {"outcomes": {"response_received": 2, private: 1},
                                               "records": [{"scope": private}]},
                  "keyed_assignment_details": {"outcomes": {"identity_observed": 3},
                                               "records": [{"selector": private}]},
                  "nac_portal_assets": {"status": "list_parsed", "count_confirmed": True,
                                        "images": [{"imageID": private}], "details": {private: {}}}}
        report = diagnostics(bundle)
        self.assertEqual(report["specialized_reads"]["hierarchy"]["outcomes"], {"response_received": 2, "other": 1})
        self.assertEqual(report["specialized_reads"]["assignments"]["outcomes"], {"identity_observed": 3})
        self.assertEqual(report["specialized_reads"]["portal-assets"]["images"], 1)
        self.assertTrue(report["specialized_reads"]["portal-assets"]["count_confirmed"])
        self.assertNotIn(private, json.dumps(report))


    def test_pagination_and_keyed_comparison_counts_are_anonymous(self):
        private = "PRIVATE-SCOPE-AND-VALUE"
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "unadapted_profiles": {"dns": {"library": {
                      "pagination_status": "schema_changed",
                      "raw_pages": [{"profiles": [{"name": private}]}, {}]}}},
                  "library": {"assignments": {"scope_reads": {"ACCESS_SWITCH": {
                      private: {"pagination_status": private, "raw_pages": []}}}}},
                  "keyed_profile_details": {"profiles": {"ACCESS_SWITCH": {private: {
                      "dns": {private: {"effective": {"status": "identity_observed",
                                  "differences": [{"kind": "missing_local", "path": private, "value": private}]}}}
                  }}}}}
        report = diagnostics(bundle)
        rows = {row["source"]: row for row in report["pagination_evidence"]}
        self.assertEqual(rows["raw_library"]["reason"], "schema_changed")
        self.assertEqual(rows["raw_library"]["pages"], 2)
        self.assertEqual(rows["raw_library"]["last_page_empty_object"], 1)
        self.assertEqual(rows["scoped"]["reason"], "other")
        comparisons = {row["comparison"]: row["reads"] for row in report["keyed_comparison_counts"]}
        self.assertEqual(comparisons, {"additional_fields_in_detail": 1, "different": 1})
        self.assertNotIn(private, json.dumps(report))


    def test_adaptive_collection_only_is_not_counted_as_an_individual_read(self):
        bundle = {"schema": 1, "kind": "configuration_audit", "collection_strategy": "deep",
                  "keyed_profile_details": {"detail_strategy": "adaptive",
                    "profiles": {"ACCESS_SWITCH": {"PRIVATE-SCOPE": {"dns": {
                        "PRIVATE-PROFILE": {"effective": {"status": "collection_only_sampled"},
                                            "local": {"status": "identity_observed"}}}}}}}}
        report = diagnostics(bundle)
        performance = report["collection_performance"]
        self.assertEqual(performance["individual_reads"], 1)
        self.assertEqual(performance["collection_only"], 1)
        self.assertEqual(performance["detail_strategy"], "adaptive")
        self.assertEqual(len(report["keyed_read_outcomes"]), 1)
        self.assertNotIn("PRIVATE-", json.dumps(report))


    def test_specialized_shapes_exclude_unrecognized_keys_and_customer_values(self):
        private = "PRIVATE-CUSTOMER"
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "keyed_assignment_details": {"records": [
                      {"raw": {"items": [{"scope-id": private, private: private}]}}]},
                  "nac_portal_assets": {"list_read": {"raw": {"items": [{"imageId": private}]}}}}
        result = diagnostics(bundle)["specialized_reads"]
        assignment = result["assignments"]["response_shapes"][0]["shape"]
        self.assertEqual(assignment["record_fields"]["items"], {"scope-id": 1})
        assets = result["portal-assets"]["response_shapes"][0]["shape"]
        self.assertEqual(assets["record_fields"]["items"], {"imageId": 1})
        self.assertNotIn(private, json.dumps(result))


    def test_assignment_rejections_and_legacy_matches_export_without_values(self):
        private = "PRIVATE-IDENTITY"
        selector = {"scope-id": "12", "device-function": "ACCESS_SWITCH",
                    "profile-type": "dns", "profile-instance": private}
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "library": {"assignments": {"rows": [selector, {**selector, "profile-instance": private + "/invalid"}]}},
                  "keyed_assignment_details": {"records": [
                      {"selector": selector, "raw": {"scope-id": 12, "persona": "ACCESS_SWITCH",
                                                     "resource": "dns/" + private}},
                      {"selector": selector, "raw": {"scope-id": 12, "persona": "ACCESS_SWITCH",
                                                     "resource": "dns"}}]},
                  "scope_hierarchy_evidence": {"records": [{"scope": private, "kind": "group",
                     "status": "request_rejected", "http_error": 400}]}}
        result = diagnostics(bundle)["specialized_reads"]
        self.assertEqual(result["assignments"]["selector_rejection_reasons"], {"unqualified_slash_instance": 1})
        self.assertEqual(result["assignments"]["retained_legacy_identity_matches"],
                         {"identity_observed": 1, "scope_only_observed": 1})
        self.assertEqual(result["hierarchy"]["scope_outcomes"], [
            {"kind": "group", "version": "v1", "status": "request_rejected", "http_error": 400, "reads": 1}])
        self.assertNotIn(private, json.dumps(result))


    def test_diagnostics_output_file_is_exclusive_and_does_not_print_json(self):
        import contextlib
        import io
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.coverage_diagnostics import main
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "config-audit-test.json"
            snapshot.write_text(json.dumps({"schema": 1, "kind": "configuration_audit"}), encoding="utf-8")
            output = root / "diagnostics.json"
            args = ["coverage_diagnostics.py", "--directory", tmp, "--output", str(output)]
            with patch("sys.argv", args), contextlib.redirect_stdout(io.StringIO()) as stdout:
                main()
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["kind"],
                             "anonymous_collection_diagnostics")
            self.assertNotIn("attempted_operations", stdout.getvalue())
            before = output.read_bytes()
            with patch("sys.argv", args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main()
            self.assertEqual(output.read_bytes(), before)

    def test_http_transport_diagnostics_are_bounded_and_anonymous(self):
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "http_get_transport": {"http_get_attempts": 25, "http_get_retries": 5,
                                         "http_get_429": 1, "http_get_5xx": 4,
                                         "custom_500_retry_sequences_suppressed": 2,
                                         "PRIVATE": "PRIVATE"}}
        report = diagnostics(bundle)["collection_performance"]["http_get_transport"]
        self.assertEqual(report, {"http_get_attempts": 25, "http_get_retries": 5,
                                 "http_get_429": 1, "http_get_5xx": 4,
                                 "custom_500_retry_sequences_suppressed": 2, "http_get_transient_errors": 0})
        del bundle["http_get_transport"]
        self.assertIsNone(diagnostics(bundle)["collection_performance"]["http_get_transport"])


    def test_endpoint_review_dispositions_are_anonymous_and_reconcile_catalog(self):
        prefix = "/network-config/v1alpha1/"
        private = "PRIVATE-IDENTIFIER"
        bundle = {"schema": 1, "kind": "configuration_audit",
                  "api_read_coverage": {"operations": [
                      {"path": prefix + "roles/:name", "attempted": 0, "received": 0},
                      {"path": prefix + "cnac-visitor", "attempted": 0, "received": 0},
                      {"path": prefix + "layer2-vlan", "attempted": 2, "received": 1, "status": private},
                      {"path": prefix + "custom-get-api", "attempted": 1, "received": 0},
                      {"path": prefix + "dns", "attempted": 1, "received": 1},
                      {"path": prefix + "dns", "attempted": 1, "received": 1},
                      {"path": prefix + "ntp", "attempted": True, "received": 1},
                      {"path": "/" + private, "attempted": 0, "received": 0}]},
                  "keyed_profile_details": {"supported_modules": ["roles"], "candidate_reads_by_module": {"roles": 3, private: 2}}}
        report = diagnostics(bundle)["endpoint_review"]
        rows = {r["path"]: r for r in report["paths"]}
        self.assertEqual(rows[prefix + "roles/:name"]["disposition"], "planned_not_read")
        self.assertEqual(rows[prefix + "cnac-visitor"]["disposition"], "privacy_excluded")
        self.assertEqual(rows[prefix + "layer2-vlan"]["read_state"], "mixed_outcomes")
        self.assertEqual(rows[prefix + "custom-get-api"]["disposition"], "failed_read")
        self.assertEqual(rows[prefix + "dns"]["disposition"], "ledger_unqualified")
        self.assertEqual(rows[prefix + "ntp"]["disposition"], "ledger_unqualified")
        self.assertEqual(rows[prefix + "roles"]["disposition"], "ledger_not_recorded")
        self.assertEqual(report["duplicate_ledger_paths"], 1)
        self.assertEqual(report["paths_in_saved_ledger"], 6)
        self.assertEqual(sum(report["dispositions"].values()), report["catalog_paths"])
        self.assertEqual(sum(sum(g.values()) for g in report["groups"].values()), report["catalog_paths"])
        self.assertNotIn(private, json.dumps(report))
        self.assertFalse(report["complete"])

    def test_compare_coverage_rejects_duplicate_selectors_and_partial_counts(self):
        from copy import deepcopy
        from aruba_central.coverage_diagnostics import compare_coverage
        view={"status":"list_parsed","count_confirmed":True}
        old={"schema":1,"kind":"configuration_audit","results":{"ACCESS_SWITCH":{"modules":{"dns":{"scope_results":[
            {"scope":"PRIVATE","local_view":deepcopy(view),"effective_view":deepcopy(view)}]}}}}}
        new=deepcopy(old)
        row=new["results"]["ACCESS_SWITCH"]["modules"]["dns"]["scope_results"][0]
        row["effective_view"]["pagination_status"]="request_failed"
        rows=new["results"]["ACCESS_SWITCH"]["modules"]["dns"]["scope_results"]
        report=compare_coverage(old,new)["selectors"]["structured"]
        self.assertEqual(report["previous_count_confirmed_now_unqualified"],1)
        rows.append(deepcopy(row))
        rows[-1]["effective_view"]={"status":"read_failed"}
        first=compare_coverage(old,new)
        rows.reverse()
        self.assertEqual(first,compare_coverage(old,new))
        result=first["selectors"]["structured"]
        self.assertEqual(result["matched_ambiguous"],2)
        self.assertEqual(result["matched_unambiguous"],0)
        self.assertEqual(result["previous_positive_now_ambiguous"],2)
        self.assertEqual(result["previous_count_confirmed_now_ambiguous"],2)
        self.assertEqual(result["previous_positive_now_unqualified"],0)
        self.assertFalse(first["authoritative_tenant_continuity_verified"])
        self.assertNotIn("PRIVATE",json.dumps(first))


class StructuredQualificationMatrixTests(unittest.TestCase):
    def test_missing_ambiguous_and_incomplete_views_are_distinct(self):
        from aruba_central.coverage_diagnostics import structured_qualification_matrix, view_summary
        def read(**kwargs):
            return {"status": "list_parsed", "profiles": {}, "count_confirmed": True, **kwargs}
        scopes = [{"id": "PRIVATE-1", "kind": "device"}, {"id": "PRIVATE-2", "kind": "device"},
                  {"id": "PRIVATE-3", "kind": "device"}, {"id": "PRIVATE-4", "kind": "site"}]
        rows = [{"scope": "PRIVATE-1", "scope_kind": "device", "local_view": read(),
                 "effective_view": read(pagination_status="request_failed")},
                {"scope": "PRIVATE-2", "scope_kind": "device", "local_view": read(), "effective_view": read()},
                {"scope": "PRIVATE-2", "scope_kind": "device", "local_view": read(), "effective_view": read()},
                {"scope": "PRIVATE-ORPHAN", "scope_kind": "device", "local_view": read(), "effective_view": read()}]
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": scopes,
                  "modules": {"ethernet-interfaces": {"scope_results": rows}}}},
                  "library": {"modules": {"dns": {"status": "empty_object", "profiles": {}}}}}
        report = structured_qualification_matrix(bundle)
        selected = [r for r in report["rows"] if r["module"] == "ethernet-interfaces"
                    and r["persona"] == "ACCESS_SWITCH"]
        local = next(r for r in selected if r["scope_kind"] == "device" and r["view"] == "local")
        effective = next(r for r in selected if r["scope_kind"] == "device" and r["view"] == "effective")
        self.assertEqual(local["expected"], 3)
        self.assertEqual(local["counted_empty"], 1)
        self.assertEqual(local["ambiguous_selector"], 1)
        self.assertEqual(local["missing_selector"], 1)
        self.assertEqual(effective["partial_collection"], 1)
        self.assertFalse(any(r["scope_kind"] == "site" for r in selected))
        self.assertEqual(sum(r.get("unexpected_observations", 0) for r in selected), 2)
        self.assertFalse(view_summary(read(pagination_status="request_failed"))["count_confirmed"])
        self.assertFalse(report["complete"])
        self.assertNotIn("PRIVATE", json.dumps(report))


class LibraryCandidateQualificationTests(unittest.TestCase):
    def test_device_only_modules_are_not_missing_library_views(self):
        from aruba_central.coverage_diagnostics import structured_qualification_matrix
        from aruba_central.central_tool import CONFIG_MODULES
        report = structured_qualification_matrix({})
        expected = {module for module, spec in CONFIG_MODULES.items() if not spec[2]}
        self.assertEqual({row["module"] for row in report["rows"]}, expected)
        self.assertIn("ethernet-interfaces", report["device_only_library_exclusions"])
        report = structured_qualification_matrix({"library": {"modules": {"ethernet-interfaces": {}}}})
        row = next(r for r in report["rows"] if r["module"] == "ethernet-interfaces")
        self.assertEqual(row["expected"], 0)
        self.assertEqual(row["unexpected_observations"], 1)
        self.assertNotIn("missing_view", row)


class PartialCollectionQualificationTests(unittest.TestCase):
    def test_pagination_rejection_does_not_erase_parsed_initial_view(self):
        from aruba_central.coverage_diagnostics import structured_qualification_matrix
        def classify(view):
            report = structured_qualification_matrix({"library": {"modules": {"system-info": view}}})
            return next(row for row in report["rows"] if row["module"] == "system-info")
        for code in (400, 403, 500):
            row = classify({"status": "list_parsed", "profiles": {"one": {"name": "one"}},
                            "pagination_status": "request_failed", "http_error": code,
                            "count_confirmed": True})
            self.assertEqual(row["partial_collection"], 1)
            self.assertNotIn("counted_positive", row)
            self.assertNotIn("selector_or_contract_rejected", row)
        self.assertEqual(classify({"status": "request_rejected", "http_error": 400})[
            "selector_or_contract_rejected"], 1)
        self.assertEqual(classify({"status": "permission_denied", "http_error": 403})["forbidden"], 1)


class CountDrivenContinuationQualificationTests(unittest.TestCase):
    @staticmethod
    def _read_and_classify(responses, *, library=False):
        from aruba_central.central_tool import read_module_view
        from aruba_central.coverage_diagnostics import structured_qualification_matrix

        class FixtureReader:
            def __init__(self):
                self.responses = iter(responses)

            def get(self, *_args, **_params):
                value = next(self.responses)
                if isinstance(value, Exception):
                    raise value
                return value

        read = read_module_view(FixtureReader(), "dns", "name", {"view-type": "LIBRARY" if library else "LOCAL"})
        if library:
            bundle = {"library": {"modules": {"dns": read}}}
        else:
            bundle = {"results": {"ACCESS_SWITCH": {
                "scopes": [{"id": "12", "kind": "device"}],
                "modules": {"dns": {"scope_results": [{
                    "scope": "12", "scope_kind": "device", "effective_view": read,
                }]}},
            }}}
        matrix = structured_qualification_matrix(bundle)
        row = next(item for item in matrix["rows"]
                   if item["module"] == "dns" and item["view"] == ("library" if library else "effective"))
        return read, row

    @staticmethod
    def _page(*identities, total=2, offset=0, limit=1):
        return {"metadata": {"total": total, "count": len(identities), "offset": offset, "limit": limit},
                "profiles": [{"name": ident} for ident in identities]}

    def _assert_outcome(self, row, state):
        from aruba_central.customer_coverage_acceptance import OUTCOMES
        self.assertEqual(row["expected"], 1)
        self.assertEqual({key: row[key] for key in OUTCOMES if key in row}, {state: 1})

    def test_count_driven_http_continuation_does_not_replace_first_observation(self):
        from aruba_central.central_tool import APIError
        for library in (False, True):
            for code, state in ((400, "selector_or_contract_rejected"), (403, "forbidden"),
                                (404, "selector_or_contract_rejected"), (405, "selector_or_contract_rejected"),
                                (422, "selector_or_contract_rejected"), (500, "read_failed")):
                with self.subTest(library=library, code=code):
                    response = APIError("fixture", code)
                    initial = self._page("SYNTHETIC-FIRST")
                    continued, row = self._read_and_classify([initial, response], library=library)
                    self.assertEqual(continued["status"], "count_mismatch")
                    self.assertEqual(continued["pagination_status"], "request_failed")
                    self.assertEqual(continued["http_error"], code)
                    self.assertEqual(continued["raw"], initial)
                    self._assert_outcome(row, "partial_collection")
                    first, row = self._read_and_classify([APIError("fixture", code)], library=library)
                    self.assertNotIn("pagination_status", first)
                    self._assert_outcome(row, state)

    def test_authentication_and_rate_limits_remain_hard_stops_at_either_stage(self):
        from aruba_central.central_tool import APIError
        for code in (401, 429):
            for initial in ([], [self._page("SYNTHETIC-FIRST")]):
                with self.subTest(code=code, continuation=bool(initial)):
                    with self.assertRaises(APIError) as failure:
                        self._read_and_classify([*initial, APIError("fixture", code)])
                    self.assertEqual(failure.exception.status, code)

    def test_count_driven_incomplete_page_shapes_remain_partial(self):
        initial = self._page("SYNTHETIC-FIRST")
        cases = (
            ("read_failed", [OSError("fixture")]),
            ("schema_changed", [{"unexpected": []}]),
            ("count_changed", [self._page("SYNTHETIC-NEXT", total=3, offset=1)]),
            ("duplicate_or_invalid_identity", [self._page("SYNTHETIC-FIRST", offset=1)]),
            ("initial_response_changed", [self._page("SYNTHETIC-OTHER", offset=0, limit=100),
                                          self._page("SYNTHETIC-NEXT", offset=1, limit=100)]),
        )
        for cause, rest in cases:
            with self.subTest(cause=cause):
                first = dict(initial)
                if cause == "initial_response_changed":
                    first["metadata"] = {k: v for k, v in initial["metadata"].items() if k != "limit"}
                read, row = self._read_and_classify([first, *rest])
                self.assertEqual(read["pagination_status"], cause)
                self.assertEqual(read["raw"], first)
                self._assert_outcome(row, "partial_collection")

    def test_page_limit_reports_partial_without_crediting_a_count(self):
        from unittest.mock import patch
        initial = self._page("SYNTHETIC-FIRST", total=3)
        # One continuation is enough to hit the terminal cap in this fixture.
        with patch("aruba_central.central_tool.range", return_value=range(1), create=True):
            read, row = self._read_and_classify([initial, self._page("SYNTHETIC-NEXT", total=3, offset=1)])
        self.assertEqual(read["pagination_status"], "page_limit_reached")
        self._assert_outcome(row, "partial_collection")

    def test_no_continuation_and_completed_continuation_keep_existing_outcomes(self):
        first, row = self._read_and_classify([OSError("fixture")])
        self.assertNotIn("pagination_status", first)
        self._assert_outcome(row, "read_failed")

        mismatch = self._page("SYNTHETIC-FIRST", total=0)
        first, row = self._read_and_classify([mismatch])
        self.assertEqual(first["status"], "count_mismatch")
        self.assertNotIn("pagination_status", first)
        self._assert_outcome(row, "schema_unqualified")

        recovered, row = self._read_and_classify([self._page("SYNTHETIC-FIRST"),
                                                   self._page("SYNTHETIC-NEXT", offset=1)])
        self.assertEqual(recovered["pagination_status"], "complete")
        self._assert_outcome(row, "counted_positive")

        # An absent continuation does not manufacture evidence about a first read.
        empty = self._page(total=0)
        first, row = self._read_and_classify([empty])
        self.assertEqual(first["status"], "list_parsed")
        self._assert_outcome(row, "counted_empty")


class AlternatePaginationDiagnosticsTests(unittest.TestCase):
    @staticmethod
    def _recover(*responses, paginate_uncounted=False, module="dns"):
        from aruba_central.central_tool import read_module_view, recover_local_view

        class FixtureReader:
            def __init__(self):
                self.responses = iter(responses)

            def get(self, *_args, **_params):
                value = next(self.responses)
                if isinstance(value, Exception):
                    raise value
                return value

        client = FixtureReader()
        identity = "device-type" if module == "device-persona-mapping" else "name"
        base = {"view-type": "LOCAL"}
        local = read_module_view(client, module, identity, {**base, "object-type": "LOCAL"})
        return recover_local_view(client, module, identity, base, local, {},
                                  paginate_uncounted=paginate_uncounted)

    @staticmethod
    def _page(*names, total=3, offset=0, counted=True, identity="name"):
        annotation = {"aruba-annotation:object_type": "LOCAL", "aruba-annotation:inherited": False}
        metadata = {"count": len(names), "offset": offset, "limit": 1}
        if counted:
            metadata.update(total=total, count_objects_in_module={"ANY": total, "LOCAL": total})
        return {"metadata": metadata, "profiles": [{identity: name, "@": annotation} for name in names]}

    @staticmethod
    def _ledger(local, *, module="dns", other=None):
        from copy import deepcopy
        bundle = {"schema": 1, "kind": "configuration_audit", "results": {
            "ACCESS_SWITCH": {"modules": {module: {"scope_results": [
                {"scope": "12", "scope_kind": "device", "local_view": local, "effective_view": other or {}},
            ]}}}}}
        before = deepcopy(bundle)
        report = diagnostics(bundle)
        return report["pagination_evidence"], before == bundle, report["complete"]

    def test_native_fallback_rows_keep_failed_and_completed_pages_separate(self):
        from aruba_central.central_tool import APIError
        rejected = self._page("PRIVATE-SYNTHETIC-REJECTED", total=0)
        first = self._page("PRIVATE-SYNTHETIC-FIRST")
        second = self._page("PRIVATE-SYNTHETIC-NEXT", offset=1)
        third = self._page("PRIVATE-SYNTHETIC-FINAL", offset=2)

        for continuation, reason, pages in (
                ((APIError("fixture", 403),), "request_failed", 0),
                ((second, APIError("fixture", 500)), "request_failed", 1),
                ((second, third), "complete", 2),
                ((None,), "schema_changed", 1)):
            with self.subTest(reason=reason, pages=pages):
                local = self._recover(rejected, first, *continuation)
                self.assertNotIn("pagination_status", local)
                ledger, unchanged, complete = self._ledger(local)
                self.assertEqual(ledger, [{"module": "dns", "source": "local_alternate",
                                          "reason": reason, "views": 1, "pages": pages,
                                          "last_page_empty_object": 0}])
                self.assertNotIn("PRIVATE-", json.dumps(ledger))
                self.assertTrue(unchanged)
                self.assertFalse(complete)

    def test_uncounted_exhaustion_and_unattempted_offset_stay_distinct(self):
        rejected = self._page("PRIVATE-REJECTED", total=0)
        first = self._page("PRIVATE-FIRST", counted=False)
        last = self._page(counted=False, offset=1)
        exhausted = self._recover(rejected, first, last, paginate_uncounted=True)
        withheld = self._recover(self._page("PRIVATE-REJECTED", total=0, identity="device-type"),
                                 self._page("PRIVATE-FIRST", counted=False, identity="device-type"),
                                 module="device-persona-mapping", paginate_uncounted=True)
        for module, local, reason, pages in (("dns", exhausted, "pagination_exhausted", 1),
                                             ("device-persona-mapping", withheld, "offset_behavior_unverified", 0)):
            with self.subTest(reason=reason):
                ledger, _, _ = self._ledger(local, module=module)
                self.assertEqual([(row["source"], row["reason"], row["pages"]) for row in ledger],
                                 [("local_alternate", reason, pages)])

    def test_missing_or_malformed_alternate_does_not_invent_pagination(self):
        from copy import deepcopy
        rejected = self._page("PRIVATE-REJECTED", total=0)
        first = self._page("PRIVATE-FIRST", total=2)
        second = self._page("PRIVATE-SECOND", total=2, offset=1)
        good = self._recover(rejected, first, second)
        for label, change in (
                ("missing metadata", lambda v: v.pop("alternate_evidence")),
                ("not a mapping", lambda v: v.update(alternate_evidence=[])),
                ("missing response", lambda v: v.pop("alternate_raw")),
                ("malformed response", lambda v: v.update(alternate_raw="PRIVATE-MALFORMED")),
                ("empty initial envelope", lambda v: v.update(alternate_raw={})),
                ("ambiguous initial envelope", lambda v: v["alternate_raw"].update(other=[])),
                ("missing pages", lambda v: v["alternate_evidence"].pop("raw_pages")),
                ("non-list pages", lambda v: v["alternate_evidence"].update(raw_pages={})),
                ("unrecognized reason", lambda v: v["alternate_evidence"].update(pagination_status="PRIVATE-REASON")),
                ("unsupported completion", lambda v: v["alternate_evidence"].update(raw_pages=[])),
                ("malformed completed page", lambda v: v["alternate_evidence"].update(raw_pages=[{}])),
                ("wrong completed page envelope", lambda v: v["alternate_evidence"].update(
                    raw_pages=[{"other": [{"name": "PRIVATE-WRONG"}]}])),
                ("mismatched completion status", lambda v: v["alternate_evidence"].update(status="count_mismatch")),
                ("unconfirmed completion", lambda v: v["alternate_evidence"].update(count_confirmed=False)),
                ("completion with HTTP failure", lambda v: v["alternate_evidence"].update(http_error=500))):
            with self.subTest(label=label):
                capture = deepcopy(good)
                change(capture)
                ledger, _, _ = self._ledger(capture, other=good)
                self.assertEqual(ledger, [])

        unpaged = self._recover(rejected, self._page("PRIVATE-FIRST", total=1))
        self.assertEqual(self._ledger(unpaged)[0], [])

    def test_alternate_success_rows_require_coherent_native_continuations(self):
        from copy import deepcopy
        rejected = self._page("PRIVATE-REJECTED", total=0)
        first = self._page("PRIVATE-FIRST")
        second = self._page("PRIVATE-SECOND", offset=1)
        third = self._page("PRIVATE-THIRD", offset=2)
        complete = self._recover(rejected, first, second, third)
        uncounted = self._recover(rejected, self._page("PRIVATE-FIRST", counted=False),
                                  self._page(counted=False, offset=1), paginate_uncounted=True)

        def duplicate_continuation(capture):
            pages = capture["alternate_evidence"]["raw_pages"]
            pages[1] = deepcopy(pages[0])
            pages[1]["metadata"]["offset"] = 2

        for label, good, change in (
                ("wrong aggregate total", complete,
                 lambda v: v["alternate_raw"]["metadata"].update(total=99)),
                ("duplicate continuation record", complete, duplicate_continuation),
                ("misplaced terminal page", uncounted,
                 lambda v: v["alternate_evidence"]["raw_pages"][-1]["metadata"].update(offset=999)),
                ("missing initial witness", uncounted, lambda v: v["alternate_evidence"].pop("initial_raw")),
                ("offset unsupported on wrong module", uncounted,
                 lambda v: v["alternate_evidence"].update(pagination_status="offset_behavior_unverified", raw_pages=[]))):
            with self.subTest(label=label):
                capture = deepcopy(good)
                change(capture)
                self.assertEqual(self._ledger(capture)[0], [])

    def test_counted_fallback_can_legitimately_replay_from_zero(self):
        rejected = self._page("PRIVATE-REJECTED", total=0)
        first = self._page("PRIVATE-FIRST")
        first_without_explicit_limit = {**first, "metadata": {
            key: value for key, value in first["metadata"].items() if key != "limit"}}
        local = self._recover(rejected, first_without_explicit_limit, first,
                              self._page("PRIVATE-SECOND", offset=1), self._page("PRIVATE-THIRD", offset=2))
        ledger, _, _ = self._ledger(local)
        self.assertEqual([(row["source"], row["reason"], row["pages"]) for row in ledger],
                         [("local_alternate", "complete", 3)])

    def test_alternate_does_not_replace_primary_pagination_row(self):
        from aruba_central.central_tool import APIError
        initial = self._page("PRIVATE-FIRST")
        followup = self._page("PRIVATE-SECOND", offset=1)
        local = self._recover(initial, followup, APIError("primary fixture", 400),
                              self._page("PRIVATE-ALTERNATE"), APIError("alternate fixture", 403))
        ledger, _, _ = self._ledger(local)
        self.assertEqual({(row["source"], row["reason"], row["pages"]) for row in ledger},
                         {("local", "request_failed", 1), ("local_alternate", "request_failed", 0)})


class UnavailableEvidenceRegisterTests(unittest.TestCase):
    def test_register_has_distinct_evidence_and_promotion_gates(self):
        from aruba_central.qualification_gaps import unavailable_evidence_register
        report = unavailable_evidence_register()
        entries = report["entries"]
        self.assertEqual(len(entries), len({r["id"] for r in entries}))
        self.assertTrue(all(r["basis"] and r["qualification_required"] for r in entries))
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["exhaustive"])
        self.assertIn("vlan_mld", {r["id"] for r in entries})
        self.assertIn("system_info_pages", {r["id"] for r in entries})


class CoverageContinuityDisclosureTests(unittest.TestCase):
    def test_comparison_distinguishes_selector_overlap_from_tenant_continuity(self):
        from copy import deepcopy
        from aruba_central.coverage_diagnostics import compare_coverage
        from test_configuration_history import snapshot
        old = snapshot()
        new = deepcopy(old)
        report = compare_coverage(old, new)
        self.assertEqual(report["comparison_basis"], "exact_selector_overlap_not_configuration_drift")
        self.assertTrue(report["continuity_guard"]["passed"])
        self.assertEqual(report["continuity_guard"]["common_unambiguous_serials"], 3)
        self.assertFalse(report["authoritative_tenant_continuity_verified"])
        new["inventory"] = [{"inventory": {"serial": "PRIVATE-OTHER"}}]
        report = compare_coverage(old, new)
        self.assertFalse(report["continuity_guard"]["passed"])
        self.assertIsNone(report["continuity_guard"]["common_unambiguous_serials"])
        self.assertNotIn("PRIVATE", json.dumps(report))


class NamedAdapterBudgetTests(unittest.TestCase):
    def test_assignment_discovery_is_not_lost_when_adapter_was_not_captured(self):
        from aruba_central.coverage_diagnostics import structured_qualification_matrix
        bundle = {"results": {"CAMPUS_AP": {"scopes": [
            {"id": "PRIVATE-1", "kind": "device"}, {"id": "PRIVATE-2", "kind": "global"}],
            "modules": {}}},
            "profile_type_discovery": {"modules": {"layer2-vlan": ["CAMPUS_AP"]}}}
        report = structured_qualification_matrix(bundle)
        row = next(r for r in report["candidate_plan"] if r["module"] == "layer2-vlan")
        self.assertFalse(row["static_candidate"])
        self.assertTrue(row["inventory_discovered"])
        self.assertFalse(row["captured_adapter"])
        self.assertEqual(row["base_scoped_gets"], 4)
        matrix = [r for r in report["rows"] if r["persona"] == "CAMPUS_AP" and r["module"] == "layer2-vlan"]
        self.assertEqual(sum(r["missing_selector"] for r in matrix), 4)
        budget = report["base_read_budget"]
        self.assertEqual(budget["total"], budget["scoped"] + budget["library"])
        self.assertEqual(budget["total"], sum(r["expected"] for r in report["rows"]))
        self.assertFalse(report["applicability_qualified"])
        self.assertIn("pagination", budget["excludes"])
        self.assertNotIn("PRIVATE", json.dumps(report))


class NamedAdapterLedgerReconciliationTests(unittest.TestCase):
    def test_collection_ledger_comparison_does_not_infer_pruning_or_retry_cost(self):
        from aruba_central.central_tool import ALPHA
        from aruba_central.coverage_diagnostics import named_adapter_budget_reconciliation
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": [{"id": "PRIVATE-ID", "kind": "device"}],
                   "modules": {}}},
                  "api_read_coverage": {"operations": [
                      {"path": ALPHA + "/dns", "attempted": 5, "received": 4},
                      {"path": ALPHA + "/dns/:name", "attempted": 100, "received": 100},
                      {"path": ALPHA + "/ntp", "attempted": 1, "received": 1},
                      {"path": ALPHA + "/ntp", "attempted": 1, "received": 1}]}}
        report = named_adapter_budget_reconciliation(bundle)
        rows = {r["module"]: r for r in report["rows"]}
        self.assertEqual(rows["dns"]["base_expected"], 3)
        self.assertEqual(rows["dns"]["logical_get_attempts"], 5)
        self.assertEqual(rows["dns"]["attempts_minus_current_base"], 2)
        self.assertEqual(rows["ntp"]["ledger_state"], "ledger_unqualified")
        self.assertIsNone(rows["ntp"]["logical_get_attempts"])
        self.assertEqual(rows["roles"]["ledger_state"], "not_recorded")
        self.assertFalse(report["difference_attribution_verified"])
        self.assertFalse(report["safe_to_apply"])
        self.assertNotIn("PRIVATE-ID", json.dumps(report))


class ConsolidatedRoadmapQualificationTests(unittest.TestCase):
    def test_offline_roadmap_reports_reinterpreted_counts_without_private_values(self):
        from unittest.mock import patch
        from aruba_central.coverage_diagnostics import roadmap_qualification
        bundle = {"schema": 1, "kind": "configuration_audit", "results": {},
                  "library": {"modules": {"roles": {"status": "list_parsed",
                      "count_confirmed": True, "profiles": {"PRIVATE": {"name": "PRIVATE"}},
                      "raw": {"profiles": [{"name": "PRIVATE"}], "metadata": {"total": None}}}}}}
        with patch("aruba_central.engineering_qualification.engineering_qualification",
                   return_value={"membership_review": {"complete": False}}), \
             patch("aruba_central.remaining_gap_qualification.saved_gap_evidence", return_value={}), \
             patch("aruba_central.keyed_qualification.keyed_qualification", return_value={}):
            report = roadmap_qualification(bundle)
        self.assertEqual(report["central_api_requests"], 0)
        self.assertEqual(report["central_mutations"], 0)
        self.assertFalse(report["complete"])
        change = report["collection_reinterpretation"]["changed_groups"][0]
        self.assertEqual(change["module"], "roles")
        self.assertEqual(change["saved_counts"]["counted_positive"], 1)
        self.assertEqual(change["current_counts"]["schema_unqualified"], 1)
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_roadmap_cli_binds_output_to_unchanged_snapshot(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.coverage_diagnostics import main
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "config-audit-test.json"
            snapshot.write_text(json.dumps({"schema": 1, "kind": "configuration_audit"}))
            output = root / "roadmap.json"
            args = ["coverage_diagnostics.py", "--directory", tmp, "--roadmap-qualification",
                    "--output", str(output)]
            def changed(bundle):
                snapshot.write_text(snapshot.read_text() + " ")
                return {"complete": False}
            with patch("sys.argv", args), patch("aruba_central.coverage_diagnostics.roadmap_qualification",
                                               side_effect=changed), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main()
            self.assertFalse(output.exists())
            with patch("sys.argv", args), patch("aruba_central.coverage_diagnostics.roadmap_qualification",
                                               return_value={"complete": False}), contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertTrue(json.loads(output.read_text())["same_capture_verified"])
