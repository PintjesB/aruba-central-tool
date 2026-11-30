import copy
import json
import unittest

from aruba_central.performance_acceptance import deep_collection_acceptance


def capture():
    view = {"status": "list_parsed", "count_confirmed": True}
    raw = {"status": "response_received", "collection_count_verified": True}
    return {"schema": 1, "kind": "configuration_audit", "region": "PRIVATE-region",
            "captured_at": "2026-11-27T10:00:00+00:00",
            "inventory": [{"inventory": {"serialNumber": "PRIVATE-serial"}}],
            "results": {"ACCESS_SWITCH": {"scopes": [{"id": "PRIVATE-global", "kind": "global"},
                       {"id": "PRIVATE-device", "kind": "device", "metadata": {"serialNumber": "PRIVATE-serial"}}],
                       "modules": {"dns": {"scope_results": [{"scope": "PRIVATE-device",
                                   "local_view": view, "effective_view": view}]}}}},
            "library": {"modules": {"dns": view}},
            "unadapted_profiles": {"dns": {"source_views": [{"persona": "ACCESS_SWITCH",
                                   "scope": "PRIVATE-device", "committed": raw, "effective": raw}], "library": raw}},
            "keyed_profile_details": {"detail_strategy": "adaptive", "profiles": {"ACCESS_SWITCH": {
                "PRIVATE-device": {"dns": {"PRIVATE-name": {"effective": {"status": "identity_observed"}}}}}}},
            "collection_strategy": "deep", "collection_checkpoint": {"enabled": False, "mixed_capture_times": False},
            "collection_timing": {"elapsed_before_save_seconds": 100.0},
            "http_get_transport": {"http_get_attempts": 1000, "http_get_429": 0, "http_get_retries": 0}}


class DeepCollectionAcceptanceTests(unittest.TestCase):
    def test_improvement_with_retained_evidence(self):
        old = capture()
        new = copy.deepcopy(old)
        new["captured_at"] = "2026-11-28T10:00:00+00:00"
        new["collection_timing"]["elapsed_before_save_seconds"] = 80
        new["http_get_transport"]["http_get_attempts"] = 800
        report = deep_collection_acceptance(old, new, confirmed=True)
        self.assertEqual(report["status"], "observed_improvement")
        self.assertEqual(report["metrics"]["wall_seconds"]["change_percent"], -20)
        self.assertTrue(report["retained_prior_selector_evidence"])
        self.assertFalse(report["safe_to_apply"])
        self.assertNotIn("PRIVATE", json.dumps(report))
        with self.assertRaises(ValueError):
            deep_collection_acceptance(old, new)
        new["http_get_transport"]["http_get_429"] = 1
        self.assertIn("rate_limit_observed", deep_collection_acceptance(old, new, confirmed=True)["blocking_reasons"])

    def test_reject_drift_resume_and_missing_metrics(self):
        old = capture()
        new = copy.deepcopy(old)
        new["captured_at"] = "2026-11-28T10:00:00+00:00"
        new["collection_checkpoint"]["mixed_capture_times"] = True
        new["results"]["ACCESS_SWITCH"]["scopes"][1]["metadata"]["siteId"] = 4
        new["results"]["ACCESS_SWITCH"]["modules"]["dns"]["scope_results"][0]["effective_view"] = {"status": "read_failed"}
        del new["http_get_transport"]["http_get_attempts"]
        report = deep_collection_acceptance(old, new, confirmed=True)
        self.assertEqual(report["status"], "not_qualified")
        self.assertTrue({"fresh_capture_required", "scope_topology_changed_or_unqualified",
                         "selector_or_qualification_regression", "missing_http_get_attempts"}
                        <= set(report["blocking_reasons"]))

    def test_duplicate_scope_identity_with_different_metadata_is_not_comparable(self):
        old=capture()
        old["results"]["ACCESS_SWITCH"]["scopes"].append(
            {"id":"PRIVATE-device","kind":"device","metadata":{"serialNumber":"PRIVATE-serial","siteId":3}})
        new=copy.deepcopy(old)
        new["captured_at"]="2026-11-28T10:00:00+00:00"
        report=deep_collection_acceptance(old,new,confirmed=True)
        self.assertFalse(report["same_scope_topology"])
        self.assertIn("scope_topology_changed_or_unqualified",report["blocking_reasons"])
