import unittest
from aruba_central.assignment_review import assignment_review
from test_inheritance_review import fixture


class AssignmentReviewTests(unittest.TestCase):
    def test_recipient_visibility_and_overlapping_assignments(self):
        entry = fixture(group="Office", global_="Office")
        body = {"vlan": 20, "name": "Office"}
        entry["modules"]["layer2-vlan"]["scope_results"].append({"scope": "5", "effective_view": {
            "status": "list_parsed", "count_confirmed": True, "profiles": {"20": {**body, "@": {"aruba-annotation:object_type": "SHARED"}}}}})
        assignment = {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH"}
        bundle = {"results": {"ACCESS_SWITCH": entry}, "library": {
            "modules": {"layer2-vlan": {"status": "list_parsed", "profiles": {"20": body}}},
            "assignments": {"status": "response_received", "rows": [
                {**assignment, "scope-id": "1"}, {**assignment, "scope-id": "4"},
                {**assignment, "scope-id": "4"}, {**assignment, "scope-id": "999"}, {}]}}}
        report = assignment_review(bundle)
        self.assertEqual(len(report["rows"]), 3)
        self.assertEqual(len(report["overlaps"]), 1)
        self.assertEqual(len(report["invalid_rows"]), 1)
        self.assertEqual(report["rows"][0]["recipients"][0]["status"], "matching_shared")
        self.assertFalse(report["rows"][-1]["scope_resolved"])
        self.assertFalse(report["complete"])
        self.assertFalse(report["safe_to_apply"])

    def test_unknown_membership_is_not_nonmembership(self):
        entry = fixture(group_known=False)
        bundle = {"results": {"ACCESS_SWITCH": entry}, "library": {"assignments": {"rows": [
            {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH", "scope-id": "4"}]}}}
        row = assignment_review(bundle)["rows"][0]
        self.assertEqual(row["known_count"], 0)
        self.assertEqual(row["unknown_count"], 1)
        self.assertEqual(row["recipients"][0]["status"], "membership_unverified")

    def test_workspace_renders_assignment_review(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from test_configuration_history import snapshot
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-test.json"
            (Path(directory) / name).write_text(json.dumps(snapshot()))
            html = Workspace(directory).assignments({"snapshot": name})
            self.assertIn('id="assignment-worklist"', html)
            self.assertIn("This does not show that none exist.", html)
            self.assertIn("Export private report JSON", html)


    def test_lazy_assignment_evidence_and_shared_analysis_cache(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from test_configuration_history import snapshot
        bundle = snapshot()
        bundle["library"]["assignments"] = {"status": "response_received", "rows": [
            {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH", "scope-id": "1"}]}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-test.json"
            path = Path(directory) / name
            path.write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            reviewed = workspace.reviewed_snapshot(name)
            binding = snapshot_binding(workspace, name, reviewed)
            with patch("aruba_central.assignment_review.assignment_review", wraps=assignment_review) as analyze:
                workspace.assessment_snapshot(reviewed)
                html = workspace.assignments({"snapshot": name})
                self.assertIn("data-inspect-url=", html)
                self.assertNotIn("Library definition captured:", html)
                self.assertEqual(analyze.call_count, 1)
                query = {"snapshot": name, "detail": "assignment", "index": "0", "binding": binding}
                self.assertIn("Library definition captured:", workspace.assignments(query))
                self.assertEqual(analyze.call_count, 1)
                self.assertIn("Export private report JSON", workspace.assignments({"snapshot": name, "export": "1", "binding": binding}))
                with self.assertRaises(ValueError):
                    workspace.assignments({**query, "binding": "stale"})
                with self.assertRaises(ValueError):
                    workspace.assignments({**query, "index": "999"})
                path.write_text(json.dumps({**bundle, "tenant_name": "Changed"}))
                with self.assertRaises(ValueError):
                    workspace.assignments(query)
                self.assertEqual(analyze.call_count, 2)


    def test_filters_retain_complete_atomic_overlap_and_do_not_mutate_report(self):
        from aruba_central.assignment_review import filter_assignment_review
        from copy import deepcopy
        def row(identity, scope, **kw):
            return {"persona": "ACCESS_SWITCH", "module": "dns", "identity": identity, "scope": scope,
                    "scope_resolved": True, "library_present": True,
                    "recipients": [{"status": "matching_shared"}], **kw}
        first, second = row("first", "1"), row("second", "2")
        missing = {**row("missing", "999"), "scope_resolved": False, "recipients": []}
        collision = {"persona": "ACCESS_SWITCH", "module": "dns", "device": "3", "identity": "*",
                     "assignments": [{"identity": "first", "scope": "1"}, {"identity": "second", "scope": "2"}]}
        report = {"rows": [first, second, missing], "overlaps": [collision], "invalid_rows": [{}]}
        original = deepcopy(report)
        filtered = filter_assignment_review(report, identity="first")
        self.assertEqual(filtered["rows"], [first])
        self.assertEqual(filtered["overlaps"], [collision])
        self.assertEqual(filter_assignment_review(report, state="overlap")["rows"], [first, second])
        self.assertEqual(filter_assignment_review(report, state="scope_unresolved")["rows"], [missing])
        self.assertEqual(filter_assignment_review(report, state="attention")["rows"], [first, second, missing])
        self.assertEqual(filter_assignment_review(report, state="no_recipients")["rows"], [])
        self.assertEqual(filter_assignment_review(report, state="scope_unresolved")["rows"], [missing])
        self.assertEqual(report, original)
        with self.assertRaises(ValueError):
            filter_assignment_review(report, state="unknown")


    def test_filtered_workspace_uses_exact_review_context(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from test_configuration_history import snapshot
        bundle = snapshot()
        assignment = {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH"}
        bundle["library"]["assignments"] = {"status": "response_received", "rows": [
            {**assignment, "scope-id": "1"}, {**assignment, "scope-id": "999"}]}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-test.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            reviewed = workspace.reviewed_snapshot(name)
            binding = snapshot_binding(workspace, name, reviewed)
            query = {"snapshot": name, "state": "scope_unresolved"}
            html = workspace.assignments(query)
            self.assertIn("Scope unresolved", html)
            self.assertIn("state=scope_unresolved", html)
            self.assertNotIn("Scope resolved</", html)
            detail = workspace.assignments({**query, "detail": "assignment", "index": "0", "binding": binding})
            self.assertIn("999", detail)
            with self.assertRaises(ValueError):
                workspace.assignments({**query, "detail": "assignment", "index": "1", "binding": binding})


    def test_direct_conflicts_do_not_qualify_matching_shared_or_confirmed_absence(self):
        from aruba_central.assignment_review import filter_assignment_review
        from test_configuration_history import snapshot
        data = snapshot()
        data["library"]["assignments"] = {"status":"response_received","rows":[
            {"profile-type":"layer2-vlan","profile-instance":"20","device-function":"ACCESS_SWITCH","scope-id":"4"}]}
        view = data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]["effective_view"]
        view["profiles"]["20"]["@"] = {"aruba-annotation:object_type":"SHARED"}
        direct={"status":"identity_observed","profile":{"vlan":20,"name":"Different"}}
        data["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"4":{"layer2-vlan":{"20":{"effective":direct}}}}}}
        report=assignment_review(data)
        recipient=report["rows"][0]["recipients"][0]
        self.assertEqual(recipient["status"],"individual_evidence_conflict")
        self.assertEqual(len(filter_assignment_review(report,state="individual_evidence_conflict")["rows"]),1)
        self.assertEqual(len(filter_assignment_review(report,state="matching_shared")["rows"]),0)
        view["profiles"].clear()
        self.assertEqual(assignment_review(data)["rows"][0]["recipients"][0]["individual_conflict"]["collection_state"],"count_confirmed_absent")
        direct["status"]="collection_only_sampled"
        self.assertEqual(assignment_review(data)["rows"][0]["recipients"][0]["status"],"not_visible")
        data["keyed_profile_details"]["profiles"]["Library"]={"":{"layer2-vlan":{"20":{"library":{"status":"identity_observed","profile":{"vlan":20,"name":"Different"}}}}}}
        report=assignment_review(data)
        self.assertIn("library_individual_conflict",report["rows"][0])
        self.assertEqual(report["rows"][0]["recipients"][0]["status"],"individual_evidence_conflict")

    def test_keyed_assignment_identity_evidence_never_resolves_scope_or_membership(self):
        from aruba_central.assignment_review import filter_assignment_review
        assignment={"profile-type":"layer2-vlan","profile-instance":"20","device-function":"ACCESS_SWITCH","scope-id":"999"}
        rows=[assignment,{**assignment,"scope-id":"998"},{**assignment,"scope-id":"997"},{**assignment,"scope-id":"996"},{**assignment,"scope-id":"995"}]
        records=[{"selector":rows[0],"status":"identity_observed","identity_format":"scope_map_resource"},
                 {"selector":rows[1],"status":"identity_observed","body_matches_inventory":False},
                 {"selector":rows[2],"status":"scope_only_observed"},
                 {"selector":rows[3],"status":"identity_unresolved"},
                 {"selector":rows[3],"status":"identity_observed"}]
        data={"results":{"ACCESS_SWITCH":fixture()},"library":{"assignments":{"rows":rows}},
              "keyed_assignment_details":{"records":records}}
        report=assignment_review(data)
        self.assertEqual([r["assignment_evidence_state"] for r in report["rows"]],
                         ["identity_observed","body_difference_observed","scope_only_observed","multiple_observations","not_collected"])
        self.assertTrue(all(not r["scope_resolved"] and not r["recipients"] for r in report["rows"]))
        self.assertEqual(len(filter_assignment_review(report,state="assignment_identity_observed")["rows"]),1)
        self.assertEqual(len(filter_assignment_review(report,state="assignment_body_difference")["rows"]),1)
        self.assertEqual(len(filter_assignment_review(report,state="assignment_identity_unverified")["rows"]),3)
        self.assertEqual(report["rows"][0]["individual_assignment_observations"],records[:1])
        self.assertFalse(report["safe_to_apply"])

    def test_exact_scope_filter_and_grouped_triage_preserve_function_context(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.assignment_review import filter_assignment_review
        from test_configuration_history import snapshot
        data=snapshot()
        row={"profile-type":"layer2-vlan","profile-instance":"20","device-function":"ACCESS_SWITCH","scope-id":"999"}
        data["library"]["assignments"]={"status":"response_received","rows":[
            row,{**row,"profile-instance":"30"},{**row,"device-function":"CAMPUS_AP"},{**row,"scope-id":"998"}]}
        report=assignment_review(data)
        self.assertEqual(len(filter_assignment_review(report,scope="999")["rows"]),3)
        self.assertEqual(len(filter_assignment_review(report,persona="ACCESS_SWITCH",scope="999")["rows"]),2)
        self.assertEqual(len(filter_assignment_review(report,scope="99")["rows"]),0)
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            html=w.assignments({"snapshot":name})
            self.assertIn("Scopes this snapshot cannot match",html)
            self.assertIn("3 scopes could not be matched",html)
            self.assertIn("scope=999",html)
            filtered=w.assignments({"snapshot":name,"persona":"ACCESS_SWITCH","scope":"999"})
            self.assertIn("1 scope could not be matched",filtered)
            self.assertNotIn("scope=998",filtered)

    def test_uncollected_assignment_functions_distinguish_inventory_and_adapter_gaps(self):
        row={"profile-type":"layer2-vlan","profile-instance":"20","scope-id":"999"}
        functions=["HYBRID_NAC","MOBILITY_GW","BRANCH_GW","OTHER_FUNCTION","CORE_SWITCH"]
        data={"results":{},"library":{"assignments":{"rows":[{**row,"device-function":p} for p in functions]}},
              "inventory":[{"identity":{"persona":"MOBILITY_GW"}}],
              "unqualified_personas":["CORE_SWITCH"]}
        rows=assignment_review(data)["rows"]
        self.assertEqual([r["function_context"] for r in rows],[
            "hybrid_nac_not_network_scope","function_in_inventory_not_collected",
            "function_not_observed_in_inventory","function_outside_network_adapter","function_adapter_unqualified"])
        self.assertTrue(all(not r["scope_resolved"] and not r["recipients"] for r in rows))
        del data["inventory"]
        self.assertEqual(assignment_review(data)["rows"][2]["function_context"],"function_inventory_unavailable")

    def test_bounded_assignment_worklist_and_exact_inspector_indices(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from test_configuration_history import snapshot
        data=snapshot()
        data["library"]["assignments"]={"status":"response_received","rows":[
            {"profile-type":"layer2-vlan","profile-instance":f"review-{i:03}","device-function":"ACCESS_SWITCH","scope-id":"999"}
            for i in range(120)]}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            query={"snapshot":name}
            html=w.assignments(query)
            self.assertIn("of 120 matching assignments",html)
            self.assertIn("review-000",html)
            self.assertNotIn("review-119",html)
            last=w.assignments({**query,"assignment_offset":"100"})
            self.assertIn("review-119",last)
            self.assertNotIn("review-000",last)
            search=w.assignments({**query,"assignment_q":"review-119"})
            self.assertIn("of 1 matching assignments",search)
            self.assertIn("review-119",search)
            self.assertNotIn("review-000",search)
            reviewed=w.reviewed_snapshot(name)
            binding=snapshot_binding(w,name,reviewed)
            self.assertIn("review-119",w.assignments({**query,"detail":"assignment","index":"119","binding":binding}))
            with self.assertRaises(ValueError):
                w.assignments({**query,"assignment_offset":"150"})

    def test_monitoring_gap_is_independent_of_configuration_and_membership(self):
        from aruba_central.assignment_review import filter_assignment_review
        entry = fixture(group="Office", global_="Office")
        body = {"vlan": 20, "name": "Office"}
        entry["modules"]["layer2-vlan"]["scope_results"].append({"scope": "5", "effective_view": {
            "status": "list_parsed", "count_confirmed": True, "profiles": {"20": {**body, "@": {"aruba-annotation:object_type": "SHARED"}}}}})
        bundle = {"results": {"ACCESS_SWITCH": entry}, "library": {
            "modules": {"layer2-vlan": {"status": "list_parsed", "profiles": {"20": body}}},
            "assignments": {"status": "response_received", "rows": [
                {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH", "scope-id": "1"}]}},
            "operational_vlans": {"ACCESS_SWITCH": {"5": {"status": "response_received", "payload": {"vlans": []}}}}}
        report = assignment_review(bundle)
        selected = filter_assignment_review(report, state="operational_not_observed")
        self.assertEqual(len(selected["rows"]), 1)
        recipient = next(d for d in selected["rows"][0]["recipients"] if d["scope"] == "5")
        self.assertEqual(recipient["status"], "matching_shared")
        self.assertEqual(recipient["operational_vlan"]["status"], "not_observed")
        self.assertFalse(recipient["operational_vlan"]["usage_verified"])
        bundle["operational_vlans"]["ACCESS_SWITCH"]["5"]["payload"]["vlans"] = [{"id": 20}]
        self.assertEqual(filter_assignment_review(assignment_review(bundle), state="operational_not_observed")["rows"], [])


    def test_partial_and_duplicate_effective_collections_never_prove_assignment_absence(self):
        from aruba_central.assignment_review import filter_assignment_review
        from test_configuration_history import snapshot
        data = snapshot()
        data["library"]["assignments"] = {"status": "response_received", "rows": [
            {"profile-type": "layer2-vlan", "profile-instance": "20", "device-function": "ACCESS_SWITCH", "scope-id": "4"}]}
        records = data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        view = records[-1]["effective_view"]
        view["profiles"].clear()
        view["count_confirmed"] = True
        view["pagination_status"] = "request_failed"
        report = assignment_review(data)
        self.assertEqual(report["rows"][0]["recipients"][0]["status"], "unverified")
        data["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"4": {"layer2-vlan": {"20": {
            "effective": {"status": "identity_observed", "profile": {"vlan": 20, "name": "Direct only"}}}}}}}}
        report = assignment_review(data)
        recipient = report["rows"][0]["recipients"][0]
        self.assertEqual(recipient["status"], "individual_only")
        self.assertFalse(recipient["count_confirmed"])
        self.assertEqual(recipient["individual_body"]["name"], "Direct only")
        self.assertEqual(len(filter_assignment_review(report, state="individual_only")["rows"]), 1)
        self.assertEqual(len(filter_assignment_review(report, state="not_visible")["rows"]), 0)
        view["pagination_status"] = "complete"
        self.assertEqual(assignment_review(data)["rows"][0]["recipients"][0]["status"], "individual_evidence_conflict")
        records.append(records[-1])
        report = assignment_review(data)
        recipient = report["rows"][0]["recipients"][0]
        self.assertEqual(recipient["status"], "ambiguous_collection")
        self.assertEqual(recipient["collection_records"], 2)
        self.assertEqual(len(filter_assignment_review(report, state="ambiguous_collection")["rows"]), 1)
        self.assertFalse(report["safe_to_apply"])


    def test_duplicate_scope_identity_never_qualifies_assignment_recipients(self):
        from aruba_central.assignment_review import filter_assignment_review
        persona="ACCESS_SWITCH"
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"device","name":"A"},
                {"id":"2","kind":"device","name":"B"},{"id":"3","kind":"device","name":"C"}]
        base={"profile-type":"layer2-vlan","profile-instance":"20","device-function":persona}
        bundle={"results":{persona:{"scopes":scopes,"modules":{}}},
                "library":{"assignments":{"rows":[{**base,"scope-id":"2"},{**base,"scope-id":"1"}]}}}
        for _ in range(2):
            report=assignment_review(bundle)
            direct, global_=report["rows"]
            self.assertFalse(direct["scope_resolved"])
            self.assertEqual(direct["scope_resolution"],"scope_identity_ambiguous")
            self.assertEqual(direct["known_count"],0)
            self.assertEqual(direct["unknown_count"],2)
            self.assertEqual({r["status"] for r in direct["recipients"]},{"membership_unverified"})
            self.assertEqual(global_["known_count"],1)
            self.assertEqual(global_["unknown_count"],1)
            self.assertFalse(report["overlaps"])
            self.assertEqual(filter_assignment_review(report,state="scope_identity_ambiguous")["rows"],[direct])
            scopes.reverse()

    def test_conflicting_assignment_inventory_bodies_are_not_silently_deduplicated(self):
        from aruba_central.assignment_review import filter_assignment_review
        row={"profile-type":"layer2-vlan","profile-instance":"20","device-function":"ACCESS_SWITCH","scope-id":"4"}
        bundle={"results":{"ACCESS_SWITCH":fixture()},"library":{"assignments":{"rows":[row,dict(row),{**row,"extra":"different"}]}}}
        report=assignment_review(bundle)
        self.assertEqual(len(report["rows"]),1)
        observed=report["rows"][0]
        self.assertEqual(observed["inventory_observation_count"],3)
        self.assertEqual(observed["inventory_body_variants"],2)
        self.assertTrue(observed["inventory_body_conflict"])
        self.assertEqual(len(observed["conflicting_inventory_observations"]),3)
        self.assertEqual(filter_assignment_review(report,state="inventory_body_conflict")["rows"],[observed])
        self.assertEqual(filter_assignment_review(report,state="attention")["rows"],[observed])
        bundle["library"]["assignments"]["rows"]=[row,dict(row)]
        self.assertFalse(assignment_review(bundle)["rows"][0]["inventory_body_conflict"])
