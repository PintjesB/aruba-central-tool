import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from aruba_central.customer_report_export import export_customer_reports
from aruba_central.detailed_assessment import expanded_differences, display_value, workbook_parts, reference_action_groups, variant_evidence_rows, variant_cards, variant_conflict_rows
from aruba_central.private_xlsx import NS
from aruba_central.dependency_evidence import reference_review
from test_consolidation import fixture


class DetailedAssessmentTests(unittest.TestCase):
    def test_actual_named_variants_and_private_offline_export(self):
        data=fixture()
        rows=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows[2]["effective_view"]["profiles"]["10"]["secret"]="SECRET-A"
        rows[3]["effective_view"]["profiles"]["10"]["secret"]="SECRET-B"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            capture=root/"config-audit-example.json"
            capture.write_text(json.dumps(data))
            out=root/"reports"
            with patch("aruba_central.central_tool.Central.get",side_effect=AssertionError("Unexpected Central GET")):
                report=export_customer_reports(root,out,detailed=True)
            self.assertTrue(report["detailed_html_written"])
            self.assertEqual(report["central_api_requests"],0)
            self.assertEqual(report["detailed_tables"],15)
            html=(out/"engineering-assessment.html").read_text(encoding="utf-8")
            self.assertIn("Divergent policy variants",html)
            self.assertIn("Omitted or null variant fields",html)
            self.assertIn("Explicit returned field differences",html)
            self.assertIn("Collection versus keyed response evidence",html)
            self.assertIn("References with positive contextual evidence",html)
            self.assertIn("Reference evidence requiring investigation",html)
            self.assertIn("Grouped reference investigations",html)
            self.assertIn("Switch A",html)
            self.assertIn("Switch B",html)
            self.assertIn("Different",html)
            self.assertIn("/secret",html)
            self.assertNotIn("SECRET-A",html)
            self.assertNotIn("SECRET-B",html)
            self.assertNotIn("Switch A",(out/"customer-assessment.html").read_text(encoding="utf-8"))
            workbooks = sorted(out.glob("engineering-assessment*.xlsx"))
            self.assertEqual(len(workbooks), report["detailed_workbooks_written"])
            self.assertTrue(workbooks)
            with ZipFile(workbooks[0]) as z:
                self.assertIsNone(z.testzip())
                for name in z.namelist():
                    ET.fromstring(z.read(name))
                sheet=z.read("xl/worksheets/sheet4.xml").decode()
                self.assertIn("/secret",sheet)
                self.assertNotIn("SECRET-A",sheet)
                self.assertIn("Variant differences",z.read("xl/workbook.xml").decode())
                self.assertIsNone(ET.fromstring(sheet).find(".//{"+NS+"}f"))

    def test_ordered_rule_position_and_missing_types_remain_explicit(self):
        left={"rules":[{"action":{"type":"ALLOW"}},{"enable":False}]}
        right={"rules":[{"action":{"type":"DENY"}},{"enable":None},{"password":"SECRET"}]}
        diffs=list(expanded_differences(left,right))
        self.assertEqual(diffs[0]["path"],["rules",0,"action","type"])
        self.assertEqual(display_value(diffs[0],"local"),'"ALLOW"')
        self.assertEqual(display_value(diffs[1],"local"),"false")
        self.assertEqual(display_value(diffs[1],"reference"),"Null")
        self.assertEqual(display_value(diffs[2],"local"),"Not returned")
        self.assertNotIn("SECRET",display_value(diffs[2],"reference"))

    def test_vlan_omissions_show_actual_nested_values_and_default_candidates(self):
        left = {"vlan": 20, "enable": True, "voice-enable": False,
                "dhcpv4-snooping": {"enable": False},
                "igmp": {"snooping": True}, "mld": {"snooping": False},
                "password": {"enable": "SECRET-NESTED"}}
        right = {"vlan": 20}
        rows = list(variant_evidence_rows("layer2-vlan", left, right))
        self.assertTrue(all(uncertain for uncertain, _ in rows))
        by_path = {row[0]: row for _, row in rows}
        self.assertEqual(by_path["/dhcpv4-snooping/enable"][2], "false")
        self.assertEqual(by_path["/dhcpv4-snooping/enable"][4], "Documented default candidate; not verified")
        self.assertEqual(by_path["/enable"][4], "Documented default candidate; not verified")
        self.assertEqual(by_path["/voice-enable"][4], "Documented default candidate; not verified")
        self.assertEqual(by_path["/igmp/snooping"][4], "Multicast state/default unverified")
        self.assertEqual(by_path["/mld/snooping"][4], "Multicast state/default unverified")
        self.assertEqual(by_path["/igmp/snooping"][2], "true")
        self.assertEqual(by_path["/mld/snooping"][2], "false")
        self.assertTrue(all(row[3] == "Omitted by API; unknown" for _, row in rows))
        self.assertNotIn("SECRET-NESTED", json.dumps(rows))
        self.assertNotIn("/password/enable", by_path)
        explicit = list(variant_evidence_rows("layer2-vlan", {"enable": True}, {"enable": False}))
        self.assertEqual(explicit, [(False, ["/enable", "value_difference", "true", "false",
                                             "Different returned values"])])
        self.assertTrue(list(variant_evidence_rows("layer2-vlan", {"enable": True}, {"enable": None}))[0][0])
        self.assertEqual(list(variant_evidence_rows("roles", {"enable": True}, {}))[0][1][4],
                         "Field omitted; effective value unknown")

    def test_variant_cards_prioritize_explicit_and_collapse_omission_only_groups(self):
        groups = [
            ["A","layer2-vlan","Omission-only","ACCESS_SWITCH","field_evidence_differs",2,4,0,0,0,"Review"],
            ["B","roles","Explicit","ACCESS_SWITCH","explicit_differences",2,2,0,0,0,"Review"]]
        explicit = [["B",1,2,"/enable","value_difference","true","false","Different returned values"]]
        omitted = [["A",1,2,"/enable","missing_reference","true","Omitted by API; unknown",
                    "Documented default candidate; not verified"]]
        sections = [(name, "", "", [], rows) for name, rows in (
            ("Policy variants",groups),("Variant members",[]),("Variant differences",explicit),
            ("Variant field evidence",omitted))]
        html = variant_cards(sections)
        self.assertLess(html.index("Explicit</h3>"), html.index("Evidence-only variant groups (1)"))
        self.assertIn('<details class="variant-omissions">', html)
        self.assertIn("No differing non-null returned values", html)
        self.assertIn("Documented default candidate; not verified", html)

    def test_alias_address_differences_are_visible_without_unmasking_unrelated_values(self):
        def alias(value):
            return {"default-value": {"ipv6-address-type-value": {"ipv6-addresses": [{"address": value}]}}}
        rows = list(variant_evidence_rows("aliases", alias("2001:db8::1"), alias("2001:db8::2")))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1][2:4], ['"2001:db8::1"', '"2001:db8::2"'])
        self.assertNotIn("2001:db8::1", json.dumps(list(variant_evidence_rows("roles", alias("2001:db8::1"), alias("2001:db8::2")))))
        self.assertNotIn("SECRET", json.dumps(list(variant_evidence_rows("aliases", alias("SECRET"), alias("2001:db8::2")))))

    def test_conflict_rows_distinguish_exact_count_omission_from_real_conflict(self):
        collection = {"name":"radius","servers-count":1,"servers":[{"name":"r1"}]}
        individual = {"name":"radius","servers":[{"name":"r1"}]}
        observation = {"scope":"1","name":"Switch A","collection_state":"present",
                       "collection_body":collection,"individual_body":individual}
        group = {"module":"server-groups","persona":"ACCESS_SWITCH","individual_conflicts":[observation]}
        before = json.dumps(group, sort_keys=True)
        rows = list(variant_conflict_rows("G", group))
        self.assertEqual(rows[0][4:8], ["Consistent API count omission","/servers-count","1","Omitted by API; unknown"])
        self.assertEqual(json.dumps(group, sort_keys=True), before)
        conflict = {**observation, "individual_body": {**individual,"servers":[{"name":"r2"}]}}
        different = list(variant_conflict_rows("H", {**group,"individual_conflicts":[conflict]}))
        self.assertTrue(all(r[4] == "Unresolved response discrepancy" for r in different))
        self.assertTrue(any(r[5] == "/servers/0/name" and r[6:8] == ['"r1"','"r2"'] for r in different))
        groups = [["G","server-groups","radius","ACCESS_SWITCH","individual_evidence_conflict",0,0,0,0,1,"Review"],
                  ["H","server-groups","radius-other","ACCESS_SWITCH","individual_evidence_conflict",0,0,0,0,1,"Review"]]
        sections = [(name,"","",[],data) for name,data in (
            ("Policy variants",groups),("Variant members",[]),("Variant differences",[]),
            ("Variant field evidence",[]),("Variant conflicts",rows+different))]
        html = variant_cards(sections)
        self.assertIn("No comparable variant pair",html)
        self.assertIn("0 unresolved conflicts · 1 consistent count omissions",html)
        self.assertIn("1 unresolved conflicts · 0 consistent count omissions",html)
        self.assertIn("Collection: 1",html)
        self.assertIn("Evidence-only variant groups (1)",html)
        self.assertLess(html.index("radius-other</h3>"),html.index("Evidence-only variant groups (1)"))

    def test_large_tables_split_without_losing_rows(self):
        section=("Test","Test","Explanation",["ID","Value"],[[n,"x"] for n in range(20)])
        with patch("aruba_central.detailed_assessment.WORKBOOK_CELL_LIMIT",30):
            parts=workbook_parts([section],"test")
        exported=[r for p in parts for name,_,rows in p if name=="Test" for r in rows]
        self.assertEqual(exported,section[-1])
        self.assertGreater(len(parts),1)


class ReferenceReviewTests(unittest.TestCase):
    def test_contextual_vlan_is_not_a_missing_dependency_or_proof_of_binding(self):
        row = {"status": "unresolved", "target_module": "layer2-vlan",
               "target": "20", "source_module": "ap-port-profiles",
               "path": ["switchport", "trunk-vlan-ranges"],
               "target_alternative_observations": [
                   {"context": "library_definition", "status": "identity_observed"},
                   {"context": "same_site_observation", "status": "identity_observed"}]}
        before = json.dumps(row, sort_keys=True)
        category, context, action = reference_review(row)
        self.assertEqual(category, "VLAN member observed in related scope")
        self.assertTrue(context)
        self.assertIn("forwarding", action)
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        for module, path in (("wlan-ssids", ["vlan-id-range"]),
                             ("named-vlan", ["vlan", "vlan-id-ranges"])):
            self.assertTrue(reference_review({**row, "source_module": module, "path": path})[1])
        self.assertFalse(reference_review({**row, "path": ["native-vlan"]})[1])
        self.assertFalse(reference_review({**row, "target_alternative_observations":
                                          row["target_alternative_observations"][:1]})[1])
        self.assertFalse(reference_review({**row, "status": "not_observed"})[1])
        self.assertFalse(reference_review({**row, "target": None})[1])

    def test_conflict_precedes_positive_context_and_individual_evidence(self):
        row = {"status": "unresolved", "target_module": "layer2-vlan",
               "target": "20", "source_module": "ap-port-profiles",
               "path": ["allowed-vlans"], "target_individual_status": "identity_observed"}
        self.assertTrue(reference_review(row)[1])
        for conflict in (
            {"status": "conflicting_observation"},
            {"target_alternative_observations": [
                {"context": "same_site_observation", "status": "individual_evidence_conflict"}]},
            {"role_vlan_name_review": {"status": "conflicting_evidence"}},
        ):
            self.assertEqual(reference_review({**row, **conflict})[:2], ("Conflicting evidence", False))

    def test_compact_ranges_nac_and_named_vlan_candidates_are_not_resolved(self):
        row = {"status": "unresolved", "target_module": "layer2-vlan",
               "target": None, "source_module": "roles", "path": ["access-vlan-name"]}
        for extra, expected in (
            ({"target_member_ranges": [[1, 4094]]}, "VLAN member range unqualified"),
            ({"source_evidence": "nac_enforcement"}, "Conditional NAC"),
            ({"role_vlan_name_review": {"status": "single_candidate_id"}}, "Named VLAN candidate observed"),
            ({"role_vlan_name_review": {"status": "multiple_candidate_ids"}}, "Ambiguous VLAN name"),
            ({}, "Target identity unqualified"),
        ):
            self.assertEqual(reference_review({**row, **extra})[:2], (expected, False))


    def test_exact_server_count_projection_is_not_a_configuration_discrepancy(self):
        row = {"status": "conflicting_observation", "source_module": "server-groups",
               "target_module": "auth-servers", "target": "radius",
               "target_evidence": "identity_observed",
               "source_body_conflict": True,
               "source_conflict_kind": "server_count_consistent_omission"}
        self.assertEqual(reference_review(row)[:2], ("Consistent API count omission", True))
        reverse = {**row, "source_module": "wlan-ssids", "target_module": "server-groups",
                   "source_body_conflict": False, "source_conflict_kind": None,
                   "target_body_conflict": True, "target_conflict_kind": "server_count_consistent_omission"}
        self.assertEqual(reference_review(reverse)[:2], ("Consistent API count omission", True))
        for changes in ({"source_conflict_kind": "server_count_mismatch"},
                        {"source_conflict_kind": "server_count_list_unavailable"},
                        {"target_body_conflict": True},
                        {"target_evidence": "target_collection_incomplete"},
                        {"source_collection_ambiguous": True},
                        {"source_module": "roles"}):
            self.assertEqual(reference_review({**row, **changes})[:2], ("Conflicting evidence", False))


    def test_gateway_only_role_fields_are_contextual_on_effective_non_gateway_devices(self):
        row = {"status": "unresolved", "source_module": "roles", "target_module": "layer2-vlan",
               "target": None, "path": ["access-vlan-name"], "persona": "CAMPUS_AP",
               "source_view": "effective", "source_scope_kind": "device"}
        expected = ("Gateway-only field on non-gateway device", True)
        self.assertEqual(reference_review(row)[:2], expected)
        self.assertEqual(reference_review({**row, "path": ["access-vlan-id"], "target": "20"})[:2], expected)
        for changes in ({"persona": "Library"}, {"persona": "BRANCH_GW"},
                        {"source_view": "saved"}, {"source_scope_kind": "site"},
                        {"path": ["vlan-parameters", "access-vlan-name"]},
                        {"status": "conflicting_observation"}, {"status": "not_observed"}):
            self.assertFalse(reference_review({**row, **changes})[1])

    def test_allowed_member_ranges_do_not_imply_all_vlans_must_exist(self):
        row = {"status": "unresolved", "source_module": "ap-port-profiles",
               "target_module": "layer2-vlan", "target": None,
               "path": ["switchport", "trunk-vlan-ranges"],
               "target_member_ranges": [[1, 19], [21, 4094]],
               "target_evidence": "set_target_view_unqualified"}
        before = json.dumps(row, sort_keys=True)
        self.assertEqual(reference_review(row)[:2], ("Explicit allowed VLAN range; availability unknown", True))
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        for changes in ({"source_module": "wlan-ssids", "path": ["vlan-id-range"]},
                        {"status": "not_observed"}, {"target_member_ranges": []},
                        {"target_evidence": "identity_unqualified"},
                        {"status": "conflicting_observation"}):
            self.assertFalse(reference_review({**row, **changes})[1])


    def test_ap_direct_vlan_requires_positive_network_side_scope_evidence(self):
        row = {"status": "unresolved", "persona": "CAMPUS_AP", "source_scope_kind": "device",
               "source_view": "effective", "target_module": "layer2-vlan", "target": "20",
               "source_module": "ap-port-profiles", "path": ["switchport", "native-vlan"],
               "target_evidence": "target_view_unqualified",
               "target_alternative_observations": [
                   {"context": "library_definition", "persona": "Library", "status": "identity_observed"},
                   {"context": "same_site_observation", "persona": "ACCESS_SWITCH", "status": "identity_observed"}]}
        before = json.dumps(row, sort_keys=True)
        self.assertEqual(reference_review(row)[:2], ("AP VLAN observed in network-side context", True))
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        for changes in ({"path": ["switchport", "access-vlan"]},
                        {"source_module": "roles", "path": ["vlan-parameters", "access-vlan"]}):
            self.assertTrue(reference_review({**row, **changes})[1])
        for changes in ({"persona": "Library"}, {"source_view": "saved"},
                        {"source_scope_kind": "site"}, {"path": ["unknown-vlan"]},
                        {"target_evidence": "target_collection_incomplete"},
                        {"target_alternative_observations": row["target_alternative_observations"][:1]},
                        {"target_alternative_observations": [
                            {"context": "same_site_observation", "persona": "CAMPUS_AP", "status": "identity_observed"}]},
                        {"status": "conflicting_observation"}, {"status": "not_observed"}):
            self.assertFalse(reference_review({**row, **changes})[1])


    def test_inactive_ap_vlan_field_requires_explicit_mode_and_preserves_conflicts(self):
        row = {"status": "unresolved", "source_module": "ap-port-profiles",
               "target_module": "layer2-vlan", "path": ["switchport", "access-vlan"],
               "target": "20", "ap_port_interface_mode": "TRUNK",
               "target_evidence": "target_view_unqualified"}
        before = json.dumps(row, sort_keys=True)
        self.assertEqual(reference_review(row)[:2],
                         ("VLAN field inactive in configured AP port mode", True))
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        self.assertTrue(reference_review({**row, "path": ["switchport", "native-vlan"],
                                         "ap_port_interface_mode": "ACCESS"})[1])
        for changes in ({"ap_port_interface_mode": "ACCESS"},
                        {"ap_port_interface_mode": None}, {"target": None},
                        {"source_module": "roles"}, {"status": "conflicting_observation"},
                        {"path": ["other", "access-vlan"]},
                        {"target_alternative_observations": [
                            {"context": "library_definition", "status": "individual_evidence_conflict"}]}):
            self.assertFalse(reference_review({**row, **changes})[1])


    def test_grouped_reference_investigations_preserve_distinct_targets_and_port_context(self):
        row = {"status": "unresolved", "persona": "CAMPUS_AP", "scope": "123",
               "source_scope_kind": "device", "source_view": "effective",
               "source_module": "ap-port-profiles", "source": "p",
               "target_module": "layer2-vlan", "path": ["switchport", "access-vlan"],
               "target": "20", "ap_port_interface_mode": "ACCESS",
               "ap_port_enable": False, "ap_port_forward_mode": "BRIDGE"}
        port = {"status": "observed", "persona": "CAMPUS_AP", "scope": "123",
                "source_scope_kind": "device", "source_view": "effective",
                "source_module": "ethernet-interfaces", "source": "1",
                "target_module": "ap-port-profiles", "target": "p", "path": ["ap-profile"]}
        rows = [row, {**row, "scope": "124"}, {**row, "persona": "Library", "scope": "Library",
                 "source_scope_kind": "library", "source_view": "library"},
                {**row, "target": "21"}, port, {**port, "source": "2", "scope": "999"},
                {**port, "source": "3", "status": "conflicting_observation"}]
        template = {**port, "source_module": "interface-profiles", "source": "tpl",
                    "path": ["ap", "ap-downlink-port-map", 0, "port-profile"]}
        rows.extend([template, {**template, "scope": "999"},
                     {**template, "persona": "Library", "scope": "Library",
                      "source_view": "library", "source_scope_kind": "library",
                      "status": "definition_observed"},
                     {**template, "status": "conflicting_observation"}])
        before = json.dumps(rows, sort_keys=True)
        groups, members = reference_action_groups(rows)
        first = next(g for g in groups if g[6] == "20")
        self.assertEqual(first[7:10], [3, 2, 1])
        self.assertEqual(first[12], 1)
        self.assertEqual(first[14:16], [1, 1])
        self.assertEqual(first[11], "Disabled / ACCESS / BRIDGE")
        self.assertEqual(members[0], members[1])
        self.assertEqual(members[0], members[2])
        self.assertNotEqual(members[0], members[3])
        self.assertNotIn(4, members)
        self.assertEqual(json.dumps(rows, sort_keys=True), before)
