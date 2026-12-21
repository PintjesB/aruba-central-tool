import unittest
from aruba_central.configuration_history import configuration_drift, reference_compliance, view_changes


def view(name="Office", confirmed=True):
    return {"status": "list_parsed", "count_confirmed": confirmed,
            "profiles": {"20": {"vlan": 20, "name": name}}}


def snapshot(name="Office"):
    scopes = [{"id": "1", "kind": "global", "name": "Global"},
              {"id": "2", "kind": "site", "name": "Site"},
              {"id": "3", "kind": "device", "name": "Reference",
               "metadata": {"siteId": "2", "serial": "A"}},
              {"id": "4", "kind": "device", "name": "Target",
               "metadata": {"siteId": "2", "serial": "B"}},
              {"id": "5", "kind": "device", "name": "Unknown",
               "metadata": {"serial": "C"}}]
    records = [{"scope": sid, "scope_kind": next(s["kind"] for s in scopes if s["id"] == sid),
                "local_view": view(value), "effective_view": view(value)}
               for sid, value in (("1", "Office"), ("3", "Office"), ("4", name))]
    return {"schema": 1, "kind": "configuration_audit", "region": "https://de1.example",
            "inventory": [{"inventory": {"serial": s}} for s in ("A", "B", "C")],
            "results": {"ACCESS_SWITCH": {"scopes": scopes,
                        "modules": {"layer2-vlan": {"scope_results": records}}}},
            "library": {"modules": {"layer2-vlan": view(name)}}}


class HistoryTests(unittest.TestCase):
    def test_drift_separates_saved_effective_and_library(self):
        a, b = snapshot(), snapshot("Changed")
        with self.assertRaises(ValueError):
            configuration_drift(a, b)
        result = configuration_drift(a, b, confirmed=True)
        self.assertEqual(result["counts"], {"changed": 3})
        self.assertEqual({r["view"] for r in result["records"]}, {"local", "effective", "library"})
        self.assertFalse(result["identity_checks"]["same_tenant_verified"])
        self.assertFalse(result["safe_to_apply"])
        b["inventory"] = [{"inventory": {"serial": "Other"}}]
        with self.assertRaises(ValueError):
            configuration_drift(a, b, confirmed=True)

    def test_missing_collection_count_is_not_a_removal(self):
        a = view()
        b = {"status": "list_parsed", "profiles": {}}
        self.assertEqual(view_changes(a, b)[0]["status"], "presence_unverified")
        b["count_confirmed"] = True
        self.assertEqual(view_changes(a, b)[0]["status"], "removed")
        self.assertEqual(view_changes(a, {"status": "request_rejected"})[0]["status"], "unavailable")
        self.assertEqual(view_changes(view(confirmed=False), view())[0]["status"], "coverage_unverified")

    def test_mixed_checkpoint_cannot_supply_a_definite_historical_presence_transition(self):
        from aruba_central.drift_review import drift_groups
        for mixed_side in ("before", "after"):
            with self.subTest(mixed_side=mixed_side):
                before, after = snapshot(), snapshot()
                mixed = before if mixed_side == "before" else after
                mixed["collection_checkpoint"] = {"mixed_capture_times": True}
                row = after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]
                row["effective_view"]["profiles"].clear()
                report = configuration_drift(before, after, confirmed=True)
                self.assertEqual(report["mixed_capture_times"], {"before": mixed_side == "before", "after": mixed_side == "after"})
                self.assertEqual(report["counts"], {"presence_unverified": 1})
                self.assertEqual(report["records"][0]["presence_observation"], "removed")
                self.assertTrue(report["records"][0]["observation_time_unverified"])
                self.assertEqual(drift_groups(report["records"], after), [])

    def test_mixed_checkpoint_keeps_observed_value_differences_without_timing_proof(self):
        from aruba_central.drift_review import drift_groups
        before, after = snapshot(), snapshot("Changed")
        before["collection_checkpoint"] = {"mixed_capture_times": True}
        report = configuration_drift(before, after, confirmed=True)
        self.assertEqual(report["counts"], {"changed": 3})
        self.assertTrue(all(row["observation_time_unverified"] for row in report["records"]))
        self.assertTrue(drift_groups(report["records"], after)[0]["observation_time_unverified"])

    def test_reference_standard_scopes_and_missing_membership(self):
        bundle = snapshot("Changed")
        result = reference_compliance(bundle, "ACCESS_SWITCH", "layer2-vlan", "3", "2")
        self.assertEqual(result["target_count"], 1)
        self.assertEqual(result["unknown_membership"], 1)
        self.assertEqual({r["device"]: r["status"] for r in result["findings"]},
                         {"Target": "differences_observed", "Unknown": "membership_unverified"})
        result = reference_compliance(snapshot(), "ACCESS_SWITCH", "layer2-vlan", "3", "4")
        self.assertEqual(result["findings"][0]["status"], "matches_reference")

    def test_historical_standard_remains_fixed_and_checks_original_device(self):
        before, current = snapshot(), snapshot("Changed")
        with self.assertRaises(ValueError):
            reference_compliance(current, "ACCESS_SWITCH", "layer2-vlan", "3", "2", baseline=before)
        result = reference_compliance(current, "ACCESS_SWITCH", "layer2-vlan", "3", "2",
                                      baseline=before, confirmed=True)
        self.assertTrue(result["historical_baseline"])
        self.assertEqual(result["target_count"], 2)
        self.assertEqual({r["device"]: r["status"] for r in result["findings"]},
                         {"Reference": "matches_reference", "Target": "differences_observed",
                          "Unknown": "membership_unverified"})
        actual = current["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]["effective_view"]
        actual["profiles"]["20"].pop("name")
        result = reference_compliance(current, "ACCESS_SWITCH", "layer2-vlan", "3", "4",
                                      baseline=before, confirmed=True)
        self.assertEqual(result["findings"][0]["status"], "verification_required")
        self.assertEqual(result["findings"][0]["differences"][0]["status"], "field_values_unavailable")

    def test_multi_module_standard_reports_differences_and_gaps_together(self):
        before, current = snapshot(), snapshot("Changed")
        entry = current["results"]["ACCESS_SWITCH"]
        entry["modules"]["dns"] = {"scope_results": [
            {"scope": "4", "effective_view": {"status": "request_rejected"}}]}
        result = reference_compliance(current, "ACCESS_SWITCH", "all", "3", "4",
                                      baseline=before, confirmed=True)
        finding = result["findings"][0]
        self.assertEqual(result["modules"], ["dns", "layer2-vlan"])
        self.assertEqual(finding["status"], "differences_observed")
        self.assertTrue(finding["has_gaps"])
        self.assertEqual(finding["module_results"]["dns"]["status"], "verification_required")
        self.assertEqual(finding["module_results"]["layer2-vlan"]["status"], "differences_observed")
        self.assertFalse(result["reference_count_confirmed"])

    def test_drift_groups_keep_views_separate_and_count_device_impact(self):
        from aruba_central.drift_review import drift_groups
        before, current = snapshot(), snapshot("Changed")
        result = configuration_drift(before, current, confirmed=True)
        groups = drift_groups(result["records"], current)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["effective_device_count"], 1)
        self.assertEqual(group["saved_scope_count"], 1)
        self.assertEqual(group["library_count"], 1)
        self.assertEqual(len(group["observations"]), 3)
        self.assertFalse(group["safe_to_apply"])

    def test_drift_groups_do_not_merge_different_transitions(self):
        from aruba_central.drift_review import drift_groups
        current = snapshot("Changed")
        rows = configuration_drift(snapshot(), current, confirmed=True)["records"]
        rows[0]["after"] = {"name": "Other"}
        groups = drift_groups(rows, current)
        self.assertEqual(len(groups), 2)

    def test_browser_routes_render_and_show_explicit_selection(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            for name, data in (("config-audit-old.json", snapshot()),
                               ("config-audit-new.json", snapshot("Changed"))):
                (Path(directory) / name).write_text(json.dumps(data))
            w = Workspace(directory)
            html = w.drift({"snapshot": "config-audit-new.json", "previous": "config-audit-old.json", "confirmed": "yes"})
            self.assertIn("Change worklist", html)
            self.assertIn("Common device serials", html)
            self.assertIn("Profile change groups", html)
            self.assertIn("Review impact", html)
            self.assertIn("Export private report JSON", html)
            html = w.standards({"snapshot": "config-audit-new.json", "persona": "ACCESS_SWITCH",
                                "module": "layer2-vlan", "reference": "3", "target": "2"})
            self.assertIn("Reference standard results", html)
            self.assertIn("Differences observed", html)
            self.assertIn("Membership unverified", html)
            html = w.standards({"snapshot": "config-audit-new.json", "persona": "ACCESS_SWITCH",
                                "module": "all", "reference": "3", "target": "2"})
            self.assertIn("All standard modules", html)
            self.assertIn("Module results", html)
            self.assertIn("Export private report JSON", html)
            html = w.standards({"snapshot": "config-audit-new.json", "baseline": "config-audit-old.json",
                                "confirmed": "yes", "persona": "ACCESS_SWITCH", "module": "layer2-vlan",
                                "reference": "3", "target": "2"})
            self.assertIn("Approved baseline snapshot", html)
            self.assertIn("Reference standard results", html)


    def test_standard_does_not_qualify_conflicting_reference_or_target_profile(self):
        data=snapshot()
        entry=data["results"]["ACCESS_SWITCH"]
        for row in entry["modules"]["layer2-vlan"]["scope_results"]:
            row["effective_view"]["profiles"]["30"]={"vlan":30,"name":"Other"}
        target=entry["modules"]["layer2-vlan"]["scope_results"][-1]["effective_view"]
        target["profiles"]["30"]["name"]="Changed"
        data["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"4":{"layer2-vlan":{"20":{
            "effective":{"status":"identity_observed","profile":{"vlan":20,"name":"Conflicting"}}}}}}}}
        result=reference_compliance(data,"ACCESS_SWITCH","layer2-vlan","3","4")["findings"][0]
        self.assertEqual(result["status"],"differences_observed")
        self.assertTrue(result["has_gaps"])
        self.assertEqual({r["status"] for r in result["differences"]},{"changed","individual_evidence_conflict"})
        rules=[{"module":"layer2-vlan","identity":"20","path":["name"],"value":"Office"}]
        result=reference_compliance(data,"ACCESS_SWITCH","layer2-vlan","3","4",field_rules=rules)["findings"][0]
        self.assertEqual(result["status"],"verification_required")
        self.assertEqual(result["differences"][0]["status"],"individual_evidence_conflict")
        data["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"]["3"]=data["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"].pop("4")
        result=reference_compliance(data,"ACCESS_SWITCH","layer2-vlan","3","4",field_rules=rules)["findings"][0]
        self.assertIsNotNone(result["differences"][0]["reference_conflict"])
        self.assertIsNone(result["differences"][0]["target_conflict"])


    def test_incomplete_pagination_and_duplicate_drift_observations(self):
        from copy import deepcopy
        partial = {"status":"list_parsed","count_confirmed":True,"pagination_status":"request_failed","profiles":{}}
        self.assertEqual(view_changes(view(),partial)[0]["status"],"presence_unverified")
        partial["profiles"] = deepcopy(view()["profiles"])
        self.assertEqual(view_changes(view(),partial)[0]["status"],"coverage_unverified")
        a,b = snapshot(),snapshot()
        rows = b["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows.append(deepcopy(rows[-1]))
        report = configuration_drift(a,b,confirmed=True)
        self.assertFalse(any(r.get("scope")=="4" and r.get("status") in ("added","removed","changed") for r in report["records"]))


class ContinuityQualificationTests(unittest.TestCase):
    def test_duplicate_serial_cannot_supply_positive_continuity(self):
        from aruba_central.configuration_history import snapshot_identity_checks
        a, b = snapshot(), snapshot()
        a["inventory"] = [{"inventory": {"serial": "A"}}] * 2
        b["inventory"] = [{"inventory": {"serial": "A"}}]
        with self.assertRaises(ValueError):
            snapshot_identity_checks(a, b)
        a["inventory"].append({"inventory": {"serial": "B"}})
        b["inventory"].append({"inventory": {"serial": "B"}})
        result = snapshot_identity_checks(a, b)
        self.assertEqual(result["common_serial_count"], 1)
        self.assertFalse(result["same_tenant_verified"])

    def test_duplicate_global_scope_in_one_function_is_ambiguous(self):
        from aruba_central.configuration_history import snapshot_identity_checks
        a, b = snapshot(), snapshot()
        scopes = a["results"]["ACCESS_SWITCH"]["scopes"]
        scopes.append(dict(scopes[0]))
        with self.assertRaises(ValueError):
            snapshot_identity_checks(a, b)
        scopes.pop()
        a["results"]["CAMPUS_AP"] = {"scopes": [dict(scopes[0])]}
        self.assertEqual(snapshot_identity_checks(a, b)["common_serial_count"], 3)


class StandardsEvidenceQualificationTests(unittest.TestCase):
    def test_duplicate_reference_and_target_views_cannot_qualify_matches(self):
        from copy import deepcopy
        for scope in ("3", "4"):
            bundle = snapshot()
            rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
            rows.append(deepcopy(next(r for r in rows if r["scope"] == scope)))
            result = reference_compliance(bundle, "ACCESS_SWITCH", "layer2-vlan", "3", "4")
            self.assertEqual(result["findings"][0]["status"], "verification_required")
        for scope in ("3", "4"):
            bundle = snapshot()
            scopes = bundle["results"]["ACCESS_SWITCH"]["scopes"]
            scopes.append(deepcopy(next(r for r in scopes if r["id"] == scope)))
            with self.assertRaises(ValueError):
                reference_compliance(bundle, "ACCESS_SWITCH", "layer2-vlan", "3", "4")

    def test_partial_reference_cannot_report_count_confirmed(self):
        bundle = snapshot()
        records = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        next(r for r in records if r["scope"] == "3")["effective_view"]["pagination_status"] = "request_failed"
        result = reference_compliance(bundle, "ACCESS_SWITCH", "layer2-vlan", "3", "4")
        self.assertFalse(result["reference_count_confirmed"])
        self.assertEqual(result["findings"][0]["status"], "verification_required")


class DefaultAnnotationDriftTests(unittest.TestCase):
    def test_default_annotation_change_is_source_drift(self):
        from aruba_central.configuration_history import view_changes
        def view(value):
            return {"status":"list_parsed","count_confirmed":True,"profiles":{
                "x":{"name":"x","@":{"aruba-annotation:is_default":value}}}}
        rows=view_changes(view(False),view(True))
        self.assertEqual(rows[0]["status"],"source_changed")
        self.assertTrue(rows[0]["source_fields"])
