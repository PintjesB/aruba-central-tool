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

    def test_prefixed_and_scoped_alias_addresses_preserve_returned_values(self):
        def alias(ip):
            return {"default-value": {"ipv6-address-type-value": {"ipv6-addresses": [{"address": ip}]}}}
        for left, right in (("2001:db8::1/64", "2001:db8::2/64"),
                            ("fe80::1%vlan1", "fe80::2%vlan1"),
                            ("fe80::1%vlan1/64", "fe80::2%vlan1/64")):
            row = list(variant_evidence_rows("aliases", alias(left), alias(right)))[0][1]
            self.assertEqual(row[2:4], [json.dumps(left), json.dumps(right)])
        for invalid in ("SECRET", "fe80::1%SECRET TOKEN", "2001:db8::1/129", "192.0.2.1"):
            row = list(variant_evidence_rows("aliases", alias(invalid), alias("2001:db8::2")))[0][1]
            self.assertEqual(row[2], "str (value omitted)")

    def test_system_vlan_alias_fallback_is_exact_and_private(self):
        def alias(value, **fields):
            return {"name": "sys_vlan_1_ipv6", "type": "ALIAS_IPV6_SYSTEM_VLAN",
                    "default-value": {"ipv6-address-type-value": {"ipv6-addresses": [{"address": value}]}},
                    **fields}
        row = list(variant_evidence_rows("aliases", alias("unfamiliar-address-form"), alias("2001:db8::2")))[0][1]
        self.assertEqual(row[2], '"unfamiliar-address-form" [address format unverified]')
        for fields in ({"name":"other-alias"}, {"type":"ALIAS_SECRET_VALUE"}):
            rows = list(variant_evidence_rows("aliases", alias("PRIVATE-MARKER", **fields),
                                                alias("2001:db8::2", **fields)))
            self.assertNotIn("PRIVATE-MARKER", json.dumps(rows))

    def test_actual_capture_dhcp_tokens_and_assignment_projection_labels(self):
        from aruba_central.detailed_assessment import assignment_recipient_review
        def alias(value):
            return {"name": "sys_vlan_1_ipv6", "default-value": {
                "ipv6-address-type-value": {"ipv6-addresses": [{"address": value}]}}}
        rows = list(variant_evidence_rows("aliases", alias("DHCP"), alias("NO_DHCP")))
        self.assertEqual(rows[0][1][2:4], ['"DHCP" [DHCP mode token]', '"NO_DHCP" [DHCP mode token]'])
        projection = {"collection_state": "present",
                      "collection_body": {"name": "radius", "servers-count": 1, "servers": [{"name": "r1"}]},
                      "individual_body": {"name": "radius", "servers": [{"name": "r1"}]}}
        zero = {"collection_state": "present",
                "collection_body": {"name": "radius", "servers-count": 0},
                "individual_body": {"name": "radius"}}
        assignment = {"module": "server-groups"}
        recipient = {"status": "individual_evidence_conflict", "individual_conflict": projection}
        before = json.dumps(recipient, sort_keys=True)
        self.assertEqual(assignment_recipient_review(assignment, recipient)[0],
                         "Consistent API count omission; raw conflict retained")
        self.assertEqual(json.dumps(recipient, sort_keys=True), before)
        self.assertEqual(assignment_recipient_review({**assignment, "library_individual_conflict": zero}, recipient)[0],
                         "Count-only evidence; membership unverified")
        conflict = {**projection, "individual_body": {"name": "radius", "servers": [{"name": "r2"}]}}
        self.assertEqual(assignment_recipient_review({**assignment, "library_individual_conflict": conflict}, recipient)[0],
                         "individual_evidence_conflict")
        self.assertEqual(assignment_recipient_review({"module": "roles"}, recipient)[0],
                         "individual_evidence_conflict")
        self.assertEqual(assignment_recipient_review(assignment, {"status": "individual_evidence_conflict"})[0],
                         "individual_evidence_conflict")

    def test_zero_count_without_list_is_evidence_only_not_confirmed_empty(self):
        from aruba_central.variant_review_evidence import variant_review_summary
        collection = {"name":"radius","servers-count":0}
        individual = {"name":"radius"}
        obs = {"scope":"1","name":"Switch A","collection_state":"present",
               "collection_body":collection,"individual_body":individual}
        group = {"module":"server-groups","persona":"ACCESS_SWITCH","variants":[],
                 "individual_conflicts":[obs]}
        rows = list(variant_conflict_rows("G", group))
        self.assertEqual(rows[0][4:8], ["Zero count; membership unverified","/servers-count","0","Omitted by API; unknown"])
        self.assertIn("no confirmed empty group", rows[0][8])
        summary = variant_review_summary([group])
        self.assertEqual(summary["evidence_only_groups"], 1)
        self.assertEqual(summary["zero_count_only_omission_groups"], 1)
        self.assertEqual(summary["consistent_count_omission_groups"], 0)
        self.assertEqual(summary["unresolved_conflict_groups"], 0)
        for other in (
            {**obs,"collection_body":{**collection,"servers-count":1}},
            {**obs,"collection_body":{**collection,"servers":None},"individual_body":{**individual,"servers":None}},
            {**obs,"individual_body":{**individual,"type":"RADIUS"}},
            {**obs,"collection_body":{**collection,"servers":[{"name":"r1"}]},"individual_body":{**individual,"servers":[{"name":"r1"}]}},
        ):
            self.assertEqual(variant_review_summary([{**group,"individual_conflicts":[other]}])["unresolved_conflict_groups"], 1)
        groups = [["G","server-groups","radius","ACCESS_SWITCH","individual_evidence_conflict",0,0,0,0,1,"Review"]]
        sections = [(name,"","",[],data) for name,data in (
            ("Policy variants",groups),("Variant members",[]),("Variant differences",[]),
            ("Variant field evidence",[]),("Variant conflicts",rows))]
        html = variant_cards(sections)
        self.assertIn("Evidence-only variant groups (1)",html)
        self.assertIn("1 zero-count membership gaps",html)
        self.assertIn("0 unresolved conflicts",html)
        self.assertIn("Raw conflict exclusions remain in effect",html)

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

    def test_report_exports_reconcile_screenshot_findings_and_browser_layout(self):
        from aruba_central.config_app import Workspace
        from aruba_central.detailed_assessment import detailed_sections
        from aruba_central.standard_evidence import conflicting_profiles
        from aruba_central.central_tool import field_differences

        data = fixture()
        entry = data["results"]["ACCESS_SWITCH"]
        def view(profiles):
            return {"status": "list_parsed", "count_confirmed": True, "profiles": profiles}
        def module(profiles_by_scope):
            return {"device_scope_only": False, "scope_results": [
                {"scope": sid, "scope_kind": "device", "local_view": view({}),
                 "effective_view": view(profiles)}
                for sid, profiles in profiles_by_scope.items()]}
        def alias(ip):
            return {"name": "sys_vlan_1_ipv6", "default-value": {
                "ipv6-address-type-value": {"ipv6-addresses": [{"address": ip}]}}}
        collection = {"name": "radius", "servers-count": 0}
        individual = {"name": "radius"}
        entry["modules"]["aliases"] = module({
            "3": {"sys_vlan_1_ipv6": alias("2001:db8::1/64")},
            "4": {"sys_vlan_1_ipv6": alias("2001:db8::2/64")}, "5": {}})
        entry["modules"]["server-groups"] = module({
            sid: {"radius": collection} for sid in ("3", "4", "5")})
        data["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {
            sid: {"server-groups": {"radius": {"effective": {
                "status": "identity_observed", "profile": individual,
                "differences": field_differences(collection, individual)}}}}
            for sid in ("3", "4", "5")}}}
        # A same-name VLAN differing only in returned field presence.
        for r in entry["modules"]["layer2-vlan"]["scope_results"]:
            if r["scope"] in ("3", "4"):
                r["effective_view"]["profiles"]["90"] = (
                    {"vlan": 90, "name": "Omission example", "enable": True,
                     "dhcpv4-snooping": {"enable": False}} if r["scope"] == "3"
                    else {"vlan": 90, "name": "Omission example"})
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            name = "config-audit-example.json"
            capture = root / name
            capture.write_text(json.dumps(data))
            original = capture.read_bytes()
            out = root / "reports"
            with patch("aruba_central.central_tool.Central.get", side_effect=AssertionError("Unexpected Central GET")):
                result = export_customer_reports(root, out, detailed=True)
                w = Workspace(root)
                bundle = w.reviewed_snapshot(name)
                summary = w.assessment_snapshot(bundle)
                sections = {s[0]: s[-1] for s in detailed_sections(w, bundle)}
            self.assertEqual(result["central_api_requests"], 0)
            self.assertEqual(capture.read_bytes(), original)
            groups = sections["Policy variants"]
            alias_group = next(g for g in groups if g[1:3] == ["aliases", "sys_vlan_1_ipv6"])
            radius = next(g for g in groups if g[1:3] == ["server-groups", "radius"])
            vlan = next(g for g in groups if g[1:3] == ["layer2-vlan", "90"])
            alias_rows = [r for r in sections["Variant differences"] if r[0] == alias_group[0]]
            self.assertEqual(len(alias_rows), 1)
            self.assertEqual(set(alias_rows[0][5:7]), {'"2001:db8::1/64"', '"2001:db8::2/64"'})
            radius_rows = [r for r in sections["Variant conflicts"] if r[0] == radius[0]]
            self.assertEqual(len(radius_rows), 3)
            self.assertTrue(all(r[4] == "Zero count; membership unverified" for r in radius_rows))
            self.assertEqual(radius[5], 0)
            self.assertFalse(any(r[0] == vlan[0] for r in sections["Variant differences"]))
            vlan_rows = [r for r in sections["Variant field evidence"] if r[0] == vlan[0]]
            self.assertEqual(len(vlan_rows), 2)
            self.assertTrue(all(r[7] == "Documented default candidate; not verified" for r in vlan_rows))
            explicit = {r[0] for r in sections["Variant differences"]}
            unresolved = {r[0] for r in sections["Variant conflicts"]
                          if r[4] not in ("Consistent API count omission", "Zero count; membership unverified")}
            self.assertEqual(summary["variants"]["review_groups"], len(explicit | unresolved))
            self.assertEqual(summary["variants"]["evidence_only_groups"], len(groups) - len(explicit | unresolved))
            self.assertEqual(summary["variants"]["returned_difference_groups"], len(explicit))
            self.assertEqual(summary["variants"]["unresolved_conflict_groups"], len(unresolved))
            self.assertEqual(summary["engineering"]["references_requiring_investigation"],
                             sum(r[0] != "Conditional NAC" for r in sections["Reference gaps"]))
            self.assertEqual(summary["engineering"]["contextual_reference_observations"],
                             len(sections["Reference context"]))
            self.assertFalse(summary["safe_to_apply"])
            self.assertTrue(conflicting_profiles(bundle, "ACCESS_SWITCH", "server-groups", "3",
                            bundle["results"]["ACCESS_SWITCH"]["modules"]["server-groups"]["scope_results"][0]["effective_view"]))

            private_html = (out / "engineering-assessment.html").read_text(encoding="utf-8")
            public_html = (out / "customer-assessment.html").read_text(encoding="utf-8")
            self.assertIn("2001:db8::1/64", private_html)
            self.assertIn("2001:db8::2/64", private_html)
            self.assertNotIn("2001:db8::1/64", public_html)
            self.assertNotIn("sys_vlan_1_ipv6", public_html)
            self.assertIn(f'<strong>{len(explicit | unresolved)}</strong> groups with returned differences or unresolved conflicts', private_html)
            all_private_xml = []
            for path in out.glob("engineering-assessment*.xlsx"):
                with ZipFile(path) as archive:
                    all_private_xml.extend(archive.read(n).decode() for n in archive.namelist()
                                           if n.startswith("xl/worksheets/"))
            self.assertTrue(any("2001:db8::1/64" in xml and "2001:db8::2/64" in xml for xml in all_private_xml))
            self.assertTrue(any("Zero count; membership unverified" in xml for xml in all_private_xml))
            with ZipFile(out / "customer-assessment.xlsx") as archive:
                self.assertNotIn("2001:db8::1/64", str([archive.read(n) for n in archive.namelist()]))
                self.assertNotIn("sys_vlan_1_ipv6", str([archive.read(n) for n in archive.namelist()]))

            # Exercise the actual exported HTML, not a mock card.
            try:
                from playwright.sync_api import sync_playwright
            except ImportError:
                return
            import shutil
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                    args=["--no-sandbox"])
                try:
                    for width in (1440, 390):
                        tab = browser.new_page(viewport={"width": width, "height": 900})
                        tab.set_content(private_html)
                        card = tab.locator(".variant-card").filter(has=tab.get_by_role("heading", name="sys_vlan_1_ipv6", exact=True))
                        self.assertTrue(card.get_by_text('"2001:db8::1/64"', exact=True).is_visible())
                        self.assertTrue(card.get_by_text('"2001:db8::2/64"', exact=True).is_visible())
                        outer = tab.locator(".customer-section > details.variant-evidence-only")
                        self.assertEqual(outer.count(), 1)
                        self.assertFalse(outer.evaluate("(el) => el.open"))
                        outer.locator(":scope > summary").click()
                        # Hidden headings are excluded from accessibility locators
                        # until their enclosing details element has been opened.
                        radius_summary = outer.locator(".variant-card > details > summary").filter(
                            has_text="Server groups radius on Access switches")
                        self.assertEqual(radius_summary.count(), 1)
                        self.assertTrue(radius_summary.is_visible())
                        radius_summary.click()
                        radius_card = tab.locator(".variant-card").filter(
                            has=tab.get_by_role("heading", name="radius", exact=True))
                        self.assertTrue(radius_card.get_by_text("No comparable variant pair.", exact=False).is_visible())
                        self.assertTrue(radius_card.get_by_text("Collection: 0", exact=True).first.is_visible())
                        self.assertTrue(tab.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                        tab.close()
                finally:
                    browser.close()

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

    def test_documented_ap_provisioning_vlan_context_preserves_raw_dependency(self):
        row = {"status": "unresolved", "source_module": "ap-port-profiles",
               "source": "wired-SetMeUp", "target_module": "layer2-vlan",
               "target": "3333", "path": ["switchport", "access-vlan"],
               "ap_port_interface_mode": "ACCESS", "persona": "CAMPUS_AP",
               "source_view": "effective", "source_scope_kind": "device",
               "target_evidence": "target_view_unqualified"}
        before = json.dumps(row, sort_keys=True)
        expected = ("Default AP guest/provisioning VLAN candidate", True)
        self.assertEqual(reference_review(row)[:2], expected)
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        library = {**row, "persona": "Library", "source_view": "library",
                   "source_scope_kind": "library", "target_evidence": "target_collection_incomplete"}
        self.assertEqual(reference_review(library)[:2], expected)
        for changes in ({"source": "custom-access"}, {"target": "3334"},
                        {"ap_port_interface_mode": None}, {"persona": "ACCESS_SWITCH"},
                        {"source_view": "saved"}, {"source_scope_kind": "site"},
                        {"target_evidence": "ambiguous_collection"},
                        {"status": "not_observed"}, {"status": "conflicting_observation"},
                        {"collection_conflict": True},
                        {"target_alternative_observations": [
                            {"status": "individual_evidence_conflict"}]}):
            self.assertFalse(reference_review({**row, **changes})[1])

    def test_mstp_range_absence_is_mapping_context_not_missing_vlan_creation(self):
        row = {"status": "not_observed", "source_module": "stp", "source": "sys-stp-profile",
               "target_module": "layer2-vlan", "path": ["mstp", 0, "mstp-vlans"],
               "target": None, "target_member_ranges": [[4, 35], [41, 49]],
               "target_evidence": "set_count_confirmed_absence", "persona": "ACCESS_SWITCH",
               "source_scope_kind": "device", "source_view": "effective"}
        before = json.dumps(row, sort_keys=True)
        self.assertEqual(reference_review(row)[:2],
                         ("MSTP mapped VLAN ranges absent from captured inventory", True))
        self.assertTrue(reference_review({**row, "source_view": "saved"})[1])
        self.assertEqual(json.dumps(row, sort_keys=True), before)
        for changes in ({"source_module": "named-vlan"}, {"path": ["rpvst-mstp-interconnect-vlan"]},
                        {"target": "4"}, {"target_member_ranges": []},
                        {"target_evidence": "set_target_collection_incomplete"},
                        {"persona": "CAMPUS_AP"}, {"source_scope_kind": "site"},
                        {"status": "conflicting_observation"}, {"source_body_conflict": True},
                        {"target_alternative_observations": [{"status": "individual_evidence_conflict"}]}):
            self.assertFalse(reference_review({**row, **changes})[1])

    def test_default_gateway_role_review_does_not_infer_generation_or_binding(self):
        row = {"status": "unresolved", "source_module": "policies", "source": "System Default GW Policy",
               "target_module": "roles", "target": "example-role",
               "path": ["security-policy", "policy-rule", 1, "condition", "source", "role"],
               "target_evidence": "target_collection_incomplete", "persona": "Library",
               "source_scope_kind": "library", "source_view": "library"}
        self.assertEqual(reference_review(row)[:2],
                         ("Default gateway policy role requires scope review", False))
        for changes in ({"source": "customer-policy"}, {"path": ["role"]},
                        {"source_view": "effective"}, {"status": "conflicting_observation"},
                        {"target_module": "layer2-vlan"}):
            self.assertNotEqual(reference_review({**row, **changes})[0],
                                "Default gateway policy role requires scope review")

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


    def test_annex_search_is_local_bounded_and_print_restores_rows(self):
        from aruba_central.detailed_assessment import detailed_html, HTML_ROW_LIMIT
        sections = [
            ("Policy variants", "Policy variants", "Review", ["Identity"],
             []),
            ("Variant members", "Variant members", "Review", ["Identity"], []),
            ("Variant differences", "Variant differences", "Review", ["Identity"], []),
            ("Variant field evidence", "Variant field evidence", "Review", ["Identity"], []),
            ("Example", "Example", "Review", ["Identity"],
             [[f"example-{i}"] for i in range(HTML_ROW_LIMIT)] + [["NOT_RENDERED"]]),
        ]
        html = detailed_html(sections, None, ["engineering-assessment.xlsx"])
        self.assertIn('for="filter-4"', html)
        self.assertIn('id="filter-4" type="search"', html)
        self.assertIn("Search this displayed table", html)
        self.assertIn("150 displayed rows", html)
        self.assertIn("Showing 150 of 151 rows", html)
        self.assertNotIn("NOT_RENDERED", html)
        self.assertIn("row.textContent.toLowerCase()", html)
        self.assertIn("status.textContent", html)
        self.assertIn(".detail-filtered { display:table-row !important; }", html)
        self.assertNotIn("<script src=", html)
        self.assertIn("example-149", html)
