import json
import unittest
from unittest.mock import Mock, patch

from aruba_central.live_collection_probe import probe, qualified_scopes


class LiveProbeTests(unittest.TestCase):
    def test_change_window_probe_reconciles_overlapping_ids(self):
        from datetime import datetime, timezone
        from aruba_central.live_collection_probe import change_window_probe, AUDIT_LOG_PATH
        rows = [
            {"id": "PRIVATE-FIRST", "occurredOn": "2026-11-21T11:55:00.000Z"},
            {"id": "PRIVATE-SECOND", "occurredOn": "2026-11-22T12:00:00.000Z"},
        ]
        def read(path, **params):
            self.assertEqual(path, AUDIT_LOG_PATH)
            self.assertEqual(params["offset"], 1)
            self.assertEqual(params["limit"], 1000)
            selected = [r for r in rows if params["start-at"] <= r["occurredOn"] <= params["end-at"]]
            return {"items": selected, "total": len(selected), "count": len(selected), "offset": 1}
        client = Mock()
        client.get.side_effect = read
        with patch("aruba_central.live_collection_probe.qualified_scopes"):
            report = change_window_probe(client, {}, now=datetime(2026, 11, 27, 12, tzinfo=timezone.utc))
        self.assertEqual(client.get.call_count, 9)
        self.assertTrue(report["window_counts_reconciled"])
        self.assertEqual(report["unique_daily_events"], 2)
        self.assertEqual(report["overlapping_events"], 1)
        self.assertFalse(report["incremental_reuse_qualified"])
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_audit_impact_qualification_targets_configuration_and_redacts_scope_values(self):
        from aruba_central.live_collection_probe import audit_impact_qualification, AUDIT_LOG_PATH
        key = "12345678-1234-1234-1234-123456789abc"
        other = "22345678-1234-1234-1234-123456789abc"
        records = {
            key: json.dumps({"auditId": key, "category": "Configuration", "action": "PRIVATE-ACTION",
                             "logDetails": {"impactRadius": [{"context": "PRIVATE-CONTEXT",
                                                              "values": ["PRIVATE-SCOPE"]}]}}),
            other: json.dumps({"auditId": other, "category": "PRIVATE-CATEGORY", "action": "PRIVATE-ACTION"})}
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "PRIVATE-SCOPE", "kind": "device"}]}}
        client = Mock()
        client.get.return_value = {"auditId": key, "scope_info": {"scope_ids": ["PRIVATE-SCOPE"]},
                                   "log_details": {"changed_fields": [{"field_label_key": "PRIVATE-FIELD"}],
                                                   "changed_json": {"private": "PRIVATE-BODY"}}}
        result = audit_impact_qualification(client, records, scopes)
        client.get.assert_called_once_with(AUDIT_LOG_PATH + "/" + key)
        self.assertEqual(result["list_categories"]["other"]["events"], 1)
        self.assertEqual(result["list_categories"]["configuration"]["impact_has_inventory_id_candidate"], 1)
        self.assertEqual(result["detail_categories"]["configuration"]["all_scope_ids_match_inventory"], 1)
        self.assertEqual(result["detail_categories"]["configuration"]["changed_fields_present"], 1)
        self.assertEqual(result["detail_categories"]["configuration"]["changed_json_present"], 1)
        self.assertFalse(result["incremental_reuse_qualified"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn(key, json.dumps(result))

    def test_change_windows_accept_limit_echo_only_with_reconciliation(self):
        from datetime import datetime, timezone
        from aruba_central.live_collection_probe import change_window_probe
        rows = [{"id": "event-one", "auditId": "12345678-1234-1234-1234-123456789abc",
                 "occurredOn": "2026-11-21T12:00:00.000Z"}]
        def read(path, **params):
            if path.endswith("/12345678-1234-1234-1234-123456789abc"):
                return {"auditId": rows[0]["auditId"], "scopeInfo": {"scopeIds": ["PRIVATE"]},
                        "logDetails": {"changedFields": [{"value": "PRIVATE"}]}}
            selected = [r for r in rows if params["start-at"] <= r["occurredOn"] <= params["end-at"]]
            return {"items": selected, "total": len(selected), "count": 1000, "offset": 1}
        client = Mock()
        client.get.side_effect = read
        with patch("aruba_central.live_collection_probe.qualified_scopes"):
            result = change_window_probe(client, {}, now=datetime(2026, 11, 27, 12, tzinfo=timezone.utc))
        self.assertTrue(result["window_counts_reconciled"])
        self.assertTrue(all(w["count_interpretation"] == "requested_limit" for w in result["daily_windows"]))
        self.assertEqual(result["audit_detail_samples"]["attempted"], 1)
        self.assertEqual(result["audit_detail_samples"]["field_presence"]["scope_ids_present"], 1)
        self.assertEqual(result["audit_detail_samples"]["field_presence"]["changed_fields_present"], 1)
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn(rows[0]["auditId"], json.dumps(result))
        self.assertFalse(result["incremental_reuse_qualified"])

    def test_change_window_probe_rejects_inconsistent_window_metadata(self):
        from datetime import datetime, timezone
        from aruba_central.live_collection_probe import change_window_probe
        client = Mock()
        client.get.return_value = {"items": [], "total": 10, "count": 100, "offset": 1}
        with patch("aruba_central.live_collection_probe.qualified_scopes"):
            report = change_window_probe(client, {}, now=datetime(2026, 11, 27, 12, tzinfo=timezone.utc))
        self.assertFalse(report["window_counts_reconciled"])
        self.assertFalse(report["broad_read"]["valid_page"])
        self.assertFalse(report["incremental_reuse_qualified"])

    def test_change_audit_probe_uses_fixed_window_and_anonymous_aggregate(self):
        from datetime import datetime, timezone
        from aruba_central.live_collection_probe import change_audit_probe, AUDIT_LOG_PATH
        row = {"id": "PRIVATE-ID", "category": "PRIVATE-CATEGORY", "scopeInfo": {
            "scopeIds": ["PRIVATE-SCOPE"]}, "logDetails": {
            "impactRadius": ["PRIVATE-IMPACT"], "changedJson": {"private": "PRIVATE-BODY"}}}
        client = Mock()
        client.get.side_effect = [{"items": [row], "total": 2},
                                  {"items": [row], "total": 2},
                                  {"items": [{"id": "PRIVATE-SECOND"}], "total": 2}]
        with patch("aruba_central.live_collection_probe.qualified_scopes") as guard:
            result = change_audit_probe(client, {}, now=datetime(2026, 11, 27, 12, tzinfo=timezone.utc))
        guard.assert_called_once_with(client, {})
        self.assertEqual([c.args[0] for c in client.get.call_args_list], [AUDIT_LOG_PATH] * 3)
        self.assertEqual([c.kwargs["offset"] for c in client.get.call_args_list], [1, 1, 101])
        self.assertEqual(client.get.call_args_list[0].kwargs["start-at"], "2026-11-20T11:59:30.000Z")
        self.assertEqual(client.get.call_args_list[0].kwargs["end-at"], "2026-11-27T11:59:30.000Z")
        self.assertTrue(result["first_page_stable"])
        self.assertEqual(result["overlapping_records"], 0)
        self.assertEqual(result["first_page"]["field_presence"]["scope_ids_present"], 1)
        self.assertEqual(result["first_page"]["field_presence"]["impact_radius_present"], 1)
        self.assertFalse(result["incremental_reuse_qualified"])
        self.assertFalse(result["complete"])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_change_audit_probe_stops_on_unavailable_schema(self):
        from aruba_central.central_tool import APIError
        from aruba_central.live_collection_probe import change_audit_probe
        for response in ({"unknownEnvelope": [{"private": "PRIVATE"}]}, APIError("audit", 403)):
            client = Mock()
            if isinstance(response, Exception):
                client.get.side_effect = response
            else:
                client.get.return_value = response
            with patch("aruba_central.live_collection_probe.qualified_scopes"):
                result = change_audit_probe(client, {})
            client.get.assert_called_once()
            self.assertIn(result["first_page"]["status"], ("schema_unresolved", "request_rejected"))
            self.assertFalse(result["incremental_reuse_qualified"])
            self.assertNotIn("PRIVATE", json.dumps(result))

    def test_performance_probe_compares_exact_typed_projection_and_page_limits(self):
        from aruba_central.live_collection_probe import performance_probe
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "12345", "kind": "device"}]}}
        one = {"name": "PRIVATE-A", "@": {"aruba-annotation:device_function": "ACCESS_SWITCH"}}
        two = {"name": "PRIVATE-B", "@": {"aruba-annotation:device_function": "CAMPUS_AP"}}
        def page(rows, total, **meta):
            return {"metadata": {"total": total, "count": len(rows), **meta}, "profiles": rows}
        client = Mock()
        client.get.side_effect = [page([one, two], 2), page([one], 1),
                                  page([one, two], 2, limit=100, offset=0),
                                  page([one, two], 2, limit=500, offset=0)]
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=scopes), patch(
            "aruba_central.central_tool.documented_offset_collections", return_value={"net-services"}
        ), patch("aruba_central.live_collection_probe.PERFORMANCE_MODULES", ("net-services",)), patch.dict(
            "aruba_central.live_collection_probe.CONFIG_MODULES", {"net-services": ("name", {"ACCESS_SWITCH"}, False)}
        ):
            result = performance_probe(client, {}, 1)
        self.assertEqual(client.get.call_count, 4)
        context = result["contexts"][0]
        self.assertEqual(context["projection"], "exact_projection")
        self.assertEqual([p["requested_limit"] for p in context["pages"]], [100, 500])
        self.assertTrue(all(p["matching_initial_prefix"] for p in context["pages"]))
        self.assertFalse(result["complete"])
        for private in ("12345", "PRIVATE-A", "PRIVATE-B"):
            self.assertNotIn(private, json.dumps(result))

    def test_performance_probe_does_not_qualify_unconfirmed_or_unannotated_projection(self):
        from aruba_central.live_collection_probe import performance_probe
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "12345", "kind": "device"}]}}
        for raw in ({"profiles": [{"name": "x"}]},
                    {"metadata": {"total": 1}, "profiles": [{"name": "x"}]}):
            client = Mock()
            client.get.return_value = raw
            with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=scopes), patch(
                "aruba_central.central_tool.documented_offset_collections", return_value={"net-services"}
            ), patch("aruba_central.live_collection_probe.PERFORMANCE_MODULES", ("net-services",)), patch.dict(
            "aruba_central.live_collection_probe.CONFIG_MODULES", {"net-services": ("name", {"ACCESS_SWITCH"}, False)}
        ):
                result = performance_probe(client, {}, 1)
            self.assertEqual(result["contexts"][0]["projection"], "unqualified")
            self.assertFalse(result["safe_to_apply"])

    def test_identity_guard_filters_replaced_devices(self):
        previous = {"region": "region", "inventory": [{"inventory": {"serial": "S1"}}],
                    "results": {"ACCESS_SWITCH": {"scopes": [{"id": "1", "kind": "global"}]}}}
        devices = [{"serial": "S1", "deviceFunction": "Access Switch"},
                   {"serial": "S2", "deviceFunction": "Access Switch"}]
        scopes = [{"id": "1", "kind": "global"},
                  {"id": "2", "kind": "device", "metadata": devices[0]},
                  {"id": "3", "kind": "device", "metadata": devices[1]}]
        with patch("aruba_central.live_collection_probe.inventory", return_value=devices), patch(
            "aruba_central.live_collection_probe.discover_scopes", return_value=(scopes, [])
        ), patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=scopes[:1]):
            qualified = qualified_scopes(Mock(base="region"), previous)
            self.assertEqual([s["id"] for s in qualified["ACCESS_SWITCH"]["scopes"]], ["1", "2"])
            with self.assertRaises(ValueError):
                qualified_scopes(Mock(base="other-region"), previous)

    def test_probe_reads_live_collections_and_keyed_evidence_without_identifiers(self):
        scopes = {"ACCESS_SWITCH": {"scopes": [
            {"id": "100", "kind": "global"}, {"id": "200", "kind": "device"},
            {"id": "300", "kind": "device"}]}}
        view = {"status": "list_parsed", "profiles": {
            "1/1/24": {"name": "1/1/24", "description": "PRIVATE-VALUE"},
            "1/1/25": {"name": "1/1/25"}}, "count_confirmed": True}
        client = Mock()
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=scopes), patch(
            "aruba_central.live_collection_probe.keyed_profile_contracts", return_value={"ethernet-interfaces": "name"}
        ), patch("aruba_central.live_collection_probe.read_module_view", return_value=view) as read, patch(
            "aruba_central.live_collection_probe.keyed_profile_read", return_value={"status": "identity_observed"}
        ) as keyed:
            result = probe(client, {}, ["ethernet-interfaces"], sample=1)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(keyed.call_count, 2)
        for call in read.call_args_list:
            self.assertEqual(call.args[3]["scope-id"], "200")
        self.assertEqual({r["view"] for r in result["keyed"]}, {"local", "effective"})
        self.assertFalse(result["complete"])
        serialized = json.dumps(result)
        for secret in ("1/1/24", "1/1/25", "PRIVATE-VALUE", "200", "300"):
            self.assertNotIn(secret, serialized)


    def test_assignment_context_reads_assigned_group_not_arbitrary_device(self):
        from aruba_central.live_collection_probe import assignment_context
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "100", "kind": "group"},
                                                 {"id": "200", "kind": "device"}]}}
        definition = {"name": "PRIVATE-PROFILE", "enable": True}
        library = {"status": "list_parsed", "profiles": {"PRIVATE-PROFILE": definition, "other": {"name": "other"}}}
        row = {"profile-type": "snmp", "profile-instance": "PRIVATE-PROFILE",
               "scope-id": "100", "device-function": "ACCESS_SWITCH"}
        assigned = {"status": "response_received", "collection_count_verified": True, "rows": [row, row]}
        shared = {"status": "list_parsed", "profiles": {"PRIVATE-PROFILE": {
            **definition, "@": {"aruba-annotation:object_type": "SHARED"}}}, "count_confirmed": True}
        with patch("aruba_central.central_tool.profile_inventory_view", side_effect=[assigned, assigned, {"status": "response_received", "rows": []}, assigned]) as inventory, patch(
            "aruba_central.live_collection_probe.read_module_view", side_effect=[shared, {"status": "empty_object"}, shared]
        ) as read:
            result = assignment_context(Mock(), "snmp", scopes, library, 1)
        self.assertEqual(inventory.call_args_list[0].kwargs, {"profile-type": "snmp"})
        self.assertEqual(inventory.call_args_list[1].kwargs, {})
        self.assertEqual(inventory.call_args_list[2].kwargs, {"scope-id": "200", "device-function": "ACCESS_SWITCH"})
        self.assertEqual(inventory.call_args_list[3].kwargs, {"scope-id": "100", "device-function": "ACCESS_SWITCH"})
        self.assertEqual(result["observed_assignments"], 1)
        self.assertEqual(result["library_profiles_without_observed_assignment"], 1)
        self.assertEqual(result["sampled_assignment_contexts"], 1)
        self.assertEqual(read.call_count, 3)
        self.assertTrue(all(c.args[3]["scope-id"] == "100" for c in read.call_args_list))
        self.assertEqual({v["observation"] for v in result["visibility"]},
                         {"matching_shared", "visibility_unverified"})
        self.assertFalse(result["complete"])
        self.assertNotIn("PRIVATE-PROFILE", json.dumps(result))
        self.assertNotIn('"100"', json.dumps(result))


    def test_empty_filtered_read_recovers_tenant_and_scoped_assignments(self):
        from aruba_central.live_collection_probe import assignment_context
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "12345", "kind": "site"}]}}
        definition = {"name": "PRIVATE-NAME"}
        library = {"status": "list_parsed", "profiles": {"PRIVATE-NAME": definition}}
        row = {"profile-type": "net-groups", "profile-instance": "PRIVATE-NAME",
               "scope-id": "12345", "device-function": "ACCESS_SWITCH"}
        other = {**row, "profile-type": "other-type", "profile-instance": "PRIVATE-OTHER"}
        empty = {"status": "response_received", "rows": [],
                 "raw": {"config-assignment": []}, "collection_count_verified": True}
        tenant = {"status": "response_received", "rows": [row, other],
                  "raw": {"config-assignment": [row, other]}}
        with patch("aruba_central.central_tool.profile_inventory_view", side_effect=[empty, tenant, tenant]), patch(
            "aruba_central.live_collection_probe.read_module_view", return_value={"status": "empty_object"}
        ):
            result = assignment_context(Mock(), "net-groups", scopes, library, 1)
        self.assertEqual(result["observed_assignments"], 1)
        self.assertEqual(result["tenant_only_assignments"], 1)
        self.assertEqual(result["additional_assignments"], 1)
        self.assertFalse(result["assignment_count_confirmed"])
        self.assertEqual(result["assignment_reads"][1]["other_type_rows"], 1)
        self.assertEqual(result["assignment_reads"][0]["response_shape"], "expected_list")
        self.assertEqual(result["invalid_or_unrelated_rows"], 0)
        self.assertFalse(result["complete"])
        for secret in ("PRIVATE-NAME", "PRIVATE-OTHER", "12345", "other-type"):
            self.assertNotIn(secret, json.dumps(result))


    def test_specialized_probe_uses_bounded_current_scopes_and_anonymous_results(self):
        from aruba_central.live_collection_probe import specialized_probe
        scopes = {"ACCESS_SWITCH": {"scopes": [
            {"id": "12345", "kind": "global"}, {"id": "23456", "kind": "device"},
            {"id": "34567", "kind": "device"}]}}
        rows = [{"scope-id": "12345", "device-function": "ACCESS_SWITCH",
                 "profile-type": "dns", "profile-instance": "PRIVATE-" + str(i)}
                for i in range(5)]
        previous = {"library": {"assignments": {"rows": rows + [{**rows[0], "profile-instance": "private/invalid"}]}},
                    "keyed_assignment_details": {"records": [{"selector": rows[0], "raw": {
                        "scope-id": 12345, "persona": "ACCESS_SWITCH", "resource": "dns/PRIVATE-0"}}]},
                    "scope_hierarchy_evidence": {"records": [
                        {"scope": "23456", "kind": "device", "status": "request_rejected"},
                        {"scope": "45678", "kind": "device", "status": "request_rejected"}]}}
        view = {"status": "request_rejected", "http_error": 400}
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=scopes), patch(
            "aruba_central.central_tool.read_raw_profile_collection", return_value=view) as read, patch(
            "aruba_central.scope_evidence.hierarchy_capture", return_value={"records": []}) as hierarchy, patch(
            "aruba_central.scope_evidence.keyed_assignment_capture", return_value={"outcomes": {"identity_observed": 2}}) as assignments, patch(
            "aruba_central.nac_assets.capture_portal_assets", return_value={"images": [], "count_confirmed": True,
                                                            "status": "list_parsed"}) as assets:
            result = specialized_probe(Mock(), previous)
        self.assertEqual(read.call_count, 18)
        self.assertEqual(len(result["collections"]), 18)
        self.assertTrue(all(c["http_error"] == 400 for c in result["collections"]))
        self.assertEqual(hierarchy.call_args.args[1], {"sample": [{"id": "23456", "kind": "device"}]})
        self.assertEqual(assignments.call_args.args[1]["rows"], rows[:2])
        self.assertEqual(result["assignments"]["retained_legacy_identity_matches"], {"identity_observed": 1})
        self.assertEqual(result["assignments"]["selector_rejection_reasons"], {"unqualified_slash_instance": 1})
        self.assertEqual(assets.call_args.kwargs, {"detail_limit": 2})
        self.assertFalse(result["complete"])
        self.assertFalse(result["safe_to_apply"])
        for private in ("12345", "23456", "34567", "45678", "PRIVATE-"):
            self.assertNotIn(private, json.dumps(result))

    def test_shared_scope_discovery_is_reused_across_functions(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_collection_probe import qualified_scopes
        shared=[{"id":"1","kind":"global"}]
        devices=[{"serial":"S1","deviceFunction":"Access Switch"},{"serial":"A1","deviceFunction":"Campus AP"}]
        records=[{"identity":{"persona":"ACCESS_SWITCH"},"inventory":devices[0]},
                 {"identity":{"persona":"CAMPUS_AP"},"inventory":devices[1]}]
        previous={"region":"region","inventory":records,"results":{"ACCESS_SWITCH":{"scopes":shared},"CAMPUS_AP":{"scopes":shared}}}
        with patch("aruba_central.live_collection_probe.inventory",return_value=devices),patch("aruba_central.live_collection_probe.inventory_capabilities",return_value=records),patch("aruba_central.live_collection_probe.snapshot_identity_checks"),patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=shared) as discovery,patch("aruba_central.live_collection_probe.discover_scopes",return_value=(shared,[])) as scopes:
            result=qualified_scopes(Mock(base="region"),previous)
            self.assertEqual(set(result),{"ACCESS_SWITCH","CAMPUS_AP"})
            discovery.assert_called_once()
            self.assertEqual(scopes.call_count,2)
            self.assertTrue(all(call.kwargs["shared_scopes"] is shared for call in scopes.call_args_list))


class InputQualificationProbeTests(unittest.TestCase):
    def test_new_firmware_probe_is_bounded_and_anonymous(self):
        from aruba_central.live_collection_probe import input_qualification_probe
        scopes = {"ACCESS_SWITCH": {"scopes": [{"id": "900012345", "kind": "global"},
            {"id": "900012346", "kind": "device"}, {"id": "900012347", "kind": "device"}]}}
        client = Mock(base="PRIVATE-REGION")
        client.get.return_value = {"device-firmware": {"site-distribution": False,
                                                         "future": "PRIVATE-VALUE"}}
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=scopes):
            report = input_qualification_probe(client, {}, budget=20)
        self.assertEqual(client.get.call_count, 5)
        self.assertEqual(report["logical_get_attempts"], 5)
        self.assertEqual(report["central_mutations"], 0)
        self.assertTrue(all(call.args[0].endswith("/device-firmware")
                            for call in client.get.call_args_list))
        observations = [r for r in report["firmware_observations"] if r["view"] != "comparison"]
        self.assertEqual(len(observations), 5)
        self.assertTrue(all(r["settings_observed"] for r in observations))
        self.assertFalse(report["authoritative_tenant_identity_verified"])
        self.assertFalse(report["complete"])
        for private in ("PRIVATE", "900012345", "900012346", "900012347"):
            self.assertNotIn(private, json.dumps(report))


    def test_site_assignment_partitions_are_counted_and_reconciled_without_private_values(self):
        from aruba_central.live_collection_probe import site_assignment_probe
        a={"serialNumber":"PRIVATE-A","scopeId":"3","siteId":"20"}
        z={"serialNumber":"PRIVATE-Z","scopeId":"4","siteId":None}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"site","metadata":{"id":20,"deviceCount":1}}]
        previous={"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":scopes}},
                  "inventory":[{"inventory":a}]}
        def page(rows):
            return {"items":rows,"total":len(rows),"count":len(rows)}
        client=Mock(base=previous["region"])
        client.get.side_effect=[page([a,z]),page([a]),page([z]),page([a,z])]
        with patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=scopes):
            report=site_assignment_probe(client,previous)
        self.assertTrue(report["reported_site_assignment_partition_reconciled"])
        self.assertEqual(report["assigned_with_exact_observed_site"],1)
        self.assertEqual(report["unassigned_with_observed_site_conflict"],0)
        self.assertEqual(report["logical_get_attempts"],4)
        self.assertEqual([c.kwargs.get("site-assigned") for c in client.get.call_args_list],
                         [None,"ASSIGNED","UNASSIGNED",None])
        self.assertFalse(report["authoritative_tenant_identity_verified"])
        self.assertFalse(report["collection_parentage_verified"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        client.change.assert_not_called()

    def test_site_assignment_partition_conflicts_or_drift_are_not_qualified(self):
        from aruba_central.live_collection_probe import site_assignment_probe
        a={"serialNumber":"PRIVATE-A","scopeId":"3","siteId":"20"}
        z={"serialNumber":"PRIVATE-Z","scopeId":"4","siteId":None}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"site","metadata":{"id":20,"deviceCount":1}}]
        previous={"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":scopes}},
                  "inventory":[{"inventory":a}]}
        def page(rows):
            return {"items":rows,"total":len(rows)}
        cases=[([a],[a,z],[a,z],"partition_overlap"),
               ([{**a,"siteId":"99"}],[z],[a,z],"partition_metadata_conflicts"),
               ([a],[z],[{**a,"siteId":"99"},z],None),
               ([a],[],[a,z],"missing_from_partitions")]
        for assigned,unassigned,after,field in cases:
            client=Mock(base=previous["region"])
            client.get.side_effect=[page([a,z]),page(assigned),page(unassigned),page(after)]
            with patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=scopes):
                report=site_assignment_probe(client,previous)
            self.assertFalse(report["reported_site_assignment_partition_reconciled"])
            if field:self.assertEqual(report[field],1)
            else:self.assertFalse(report["baseline_identity_and_site_fields_stable"])
        client=Mock(base=previous["region"])
        client.get.return_value={"items":[a]}
        with self.assertRaises(ValueError):site_assignment_probe(client,previous)
        self.assertEqual(client.get.call_count,1)


    def test_remaining_membership_qualification_reconciles_counted_filters_and_parentage(self):
        from aruba_central.live_collection_probe import membership_qualification_probe
        a={"serialNumber":"PRIVATE-A","scopeId":"3","siteId":"20","deviceGroupId":60,
           "deviceGroupName":"PRIVATE-GROUP","isProvisioned":"Yes","deviceFunction":"ACCESS_SWITCH",
           "deviceType":"SWITCH","model":"PRIVATE-MODEL","firmwareVersion":"10.16.1000"}
        z={"serialNumber":"PRIVATE-Z","scopeId":"4","siteId":"20","deviceGroupId":60,
           "deviceGroupName":"PRIVATE-GROUP","isProvisioned":"No"}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"site","metadata":{"id":20,"collectionId":40,"deviceCount":2}},
                {"id":"5","kind":"collection","metadata":{"id":40,"siteCount":1,"deviceCount":2}},
                {"id":"6","kind":"group","name":"PRIVATE-GROUP","metadata":{"id":60,"deviceCount":2}}]
        previous={"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":scopes}},
                  "inventory":[{"inventory":a}]}
        def page(rows):return {"items":rows,"total":len(rows),"count":len(rows)}
        client=Mock(base=previous["region"])
        client.get.side_effect=[page([a,z]),page([a,z]),page([a]),page([z]),page([a,z])]
        with patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=scopes) as discovery:
            report=membership_qualification_probe(client,previous)
        self.assertEqual(discovery.call_count,2)
        self.assertTrue(all(call.kwargs["require_total"] for call in discovery.call_args_list))
        self.assertEqual(report["group_outcomes"],{"exact_counted_membership":1})
        self.assertTrue(report["all_group_memberships_reconciled"])
        self.assertEqual(report["devices_with_observed_group"],2)
        self.assertEqual(report["site_parent_observations"],{"exact_parent_observed":1})
        self.assertEqual(report["collection_site_counts"],{"site_count_matches":1})
        self.assertEqual(report["collection_device_counts"],{"observed_count_matches":1})
        self.assertEqual(report["provisioning_filters"]["provisioned"]["state"],"exact_counted_membership")
        self.assertEqual(report["provisioning_filters"]["not_provisioned"]["returned"],1)
        self.assertEqual(report["platform_fields_observed"]["model"],1)
        self.assertEqual([call.kwargs.get("filter") for call in client.get.call_args_list],
                         [None,"deviceGroupName eq 'PRIVATE-GROUP'","isProvisioned eq 'Yes'",
                          "isProvisioned eq 'No'",None])
        self.assertEqual(report["logical_get_attempts"],5)
        for key in ("configuration_authority_verified","platform_applicability_verified",
                    "authoritative_tenant_identity_verified","collection_parentage_verified","safe_to_apply"):
            self.assertFalse(report[key])
        self.assertNotIn("PRIVATE",json.dumps(report))
        client.change.assert_not_called()

    def test_remaining_membership_qualification_retains_mismatch_and_null_parent(self):
        from aruba_central.live_collection_probe import membership_qualification_probe
        a={"serialNumber":"EXAMPLE-A","scopeId":"3","siteId":"20","deviceGroupId":60,
           "deviceGroupName":"EXAMPLE-GROUP","isProvisioned":"Yes"}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"site","metadata":{"id":20,"collectionId":None}},
                {"id":"6","kind":"group","name":"EXAMPLE-GROUP","metadata":{"id":60,"deviceCount":1}}]
        previous={"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":scopes}},
                  "inventory":[{"inventory":a}]}
        def page(rows):return {"items":rows,"total":len(rows)}
        client=Mock(base=previous["region"])
        client.get.side_effect=[page([a]),page([]),page([]),page([a]),page([{**a,"siteId":"21"}])]
        with patch("aruba_central.live_collection_probe.discover_shared_scopes",return_value=scopes):
            report=membership_qualification_probe(client,previous)
        self.assertEqual(report["group_outcomes"],{"filtered_membership_conflict":1})
        self.assertFalse(report["all_group_memberships_reconciled"])
        self.assertFalse(report["inventory_and_scope_fields_stable"])
        self.assertEqual(report["site_parent_observations"],{"explicit_null_parent":1})
        self.assertEqual(report["site_collections"],0)
        self.assertEqual(report["provisioning_filters"]["provisioned"]["state"],"filtered_membership_conflict")
        self.assertEqual(report["provisioning_filters"]["not_provisioned"]["state"],"filtered_membership_conflict")
        self.assertFalse(report["collection_parentage_verified"])

class ExactPlatformMappingProbeTests(unittest.TestCase):
    def fixture(self):
        raw = {"scopeId": "123", "serialNumber": "PRIVATE-SERIAL",
               "deviceType": "PRIVATE-TYPE", "deviceFunction": "CAMPUS_AP",
               "model": "PRIVATE-MODEL", "firmwareVersion": "PRIVATE-FW"}
        other = dict(raw, scopeId="124", serialNumber="PRIVATE-OTHER")
        scopes = [{"id": r["scopeId"], "kind": "device", "metadata": dict(r)} for r in (raw, other)]
        bundle = {"region": "https://example", "inventory": [{"inventory": r} for r in (raw, other)],
                  "results": {"CAMPUS_AP": {"scopes": scopes, "modules": {
                      "device-persona-mapping": {"scope_results": [
                          {"scope": s["id"], "effective_view": {"status": "list_parsed", "profiles": {}}}
                          for s in scopes]}}}}}
        return bundle, {"CAMPUS_AP": {"scopes": scopes}}

    def test_exact_key_once_per_distinct_pair(self):
        from aruba_central.live_collection_probe import platform_mapping_probe
        bundle, current = self.fixture()
        client = Mock(base=bundle["region"])
        body = {"device-type": "PRIVATE-TYPE",
                "supported-persona": [{"value": "Campus Access Point"}]}
        client.get.return_value = body
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=current):
            result = platform_mapping_probe(client, bundle)
        self.assertEqual(result["candidate_groups"], 1)
        self.assertEqual(result["candidate_devices"], 2)
        self.assertEqual(client.get.call_count, 2)
        self.assertTrue(all(call.args[0].endswith("/device-persona-mapping/PRIVATE-TYPE") for call in client.get.call_args_list))
        self.assertEqual(client.get.call_args_list[0].kwargs["view-type"], "LIBRARY")
        self.assertEqual(client.get.call_args_list[1].kwargs["scope-id"], "123")
        row = result["observations"][0]
        self.assertEqual(row["selected_scope"]["function_evidence"], "documented_function_alias_observed")
        self.assertTrue(row["exact_library_scope_body_agreement"])
        self.assertFalse(result["platform_applicability_verified"])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_no_repeat_and_no_drifted_scope(self):
        from copy import deepcopy
        from aruba_central.live_collection_probe import platform_mapping_probe
        bundle, current = self.fixture()
        current = deepcopy(current)
        client = Mock(base=bundle["region"])
        for scope in current["CAMPUS_AP"]["scopes"]:
            scope["metadata"]["model"] = "DRIFTED"
        with patch("aruba_central.live_collection_probe.qualified_scopes", return_value=current):
            report = platform_mapping_probe(client, bundle)
        self.assertFalse(report["observations"][0]["selected_device_identity_stable"])
        client.get.assert_not_called()
        bundle["keyed_profile_details"] = {"profiles": {"CAMPUS_AP": {
            sid: {"device-persona-mapping": {"PRIVATE-TYPE": {"effective": {"status": "request_rejected"}}}}
            for sid in ("123", "124")}}}
        with patch("aruba_central.live_collection_probe.qualified_scopes") as discovery:
            report = platform_mapping_probe(client, bundle)
        self.assertEqual(report["candidate_groups"], 0)
        discovery.assert_not_called()
        client.get.assert_not_called()

class RemainingContractProbeTests(unittest.TestCase):
    def test_one_discovery_and_stable_switch_selection(self):
        from aruba_central.live_collection_probe import remaining_contract_probe
        scopes=[{"id":"1","kind":"device","metadata":{"serialNumber":"PRIVATE"}},
                {"id":"2","kind":"device","metadata":{"serialNumber":"PRIVATE2"}}]
        bundle={"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":scopes,
            "modules":{"portchannels":{"scope_results":[{"scope":"2","effective_view":{
                "status":"list_parsed","profiles":{"PRIVATE-LAG":{}}}}]}}}}}
        client=Mock(base=bundle["region"])
        with patch("aruba_central.live_collection_probe.qualified_scopes",return_value=bundle["results"]) as discover, \
             patch("aruba_central.live_collection_probe.platform_mapping_probe",return_value={"complete":False}) as platform, \
             patch("aruba_central.operational_gap_qualification.lag_membership_corroboration",return_value={"complete_lag_enumeration_verified":False}) as lag:
            report=remaining_contract_probe(client,bundle)
        discover.assert_called_once()
        self.assertIs(platform.call_args.kwargs["current"],bundle["results"])
        self.assertEqual(lag.call_args.args[1],scopes[1]["metadata"])
        self.assertEqual(report["central_mutations"],0)
        self.assertFalse(report["complete"])
        self.assertNotIn("PRIVATE",json.dumps(report))

