import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import digest, snapshot_binding
from test_consolidation import fixture


class ReferenceWorklistTests(unittest.TestCase):
    def test_filtered_rows_lazy_details_and_complete_export(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-test.json"
            path = Path(directory) / name
            path.write_text(json.dumps(fixture()))
            w = Workspace(directory)
            refs = [{"persona": "ACCESS_SWITCH", "device": "Switch", "scope": "1",
                     "source_module": "roles", "source": f"role-{i:03d}", "source_view": "effective",
                     "target_module": "policies", "target": "policy", "path": ["rule"],
                     "status": "unresolved", "target_evidence": "target_collection_incomplete"}
                    for i in range(120)]
            refs[-1]["private-evidence"] = "last-private-marker"
            refs.append({**refs[0], "source": "resolved-only", "status": "observed"})
            query = {"snapshot": name, "workflow": "references"}
            bundle = w.reviewed_snapshot(name)
            binding = digest([snapshot_binding(w,name,bundle), "references"])
            with patch.object(w, "advanced_snapshot", return_value={"references":refs,"shadowed":[],
                         "port_groups":[],"library_duplicates":[]}):
                html = w.advanced(query)
                self.assertIn("of 120 matching observations", html)
                self.assertIn("role-049", html)
                self.assertNotIn("role-050", html)
                self.assertNotIn("last-private-marker", html)
                self.assertNotIn("resolved-only", html)
                self.assertIn("target collection incomplete", html.lower())
                last = w.advanced({**query,"ref_offset":"100"})
                self.assertIn("role-119", last)
                self.assertNotIn("last-private-marker", last)
                filtered = w.advanced({**query,"ref_q":"role-119","ref_module":"policies"})
                self.assertIn("of 1 matching observations", filtered)
                self.assertIn("of 120 matching observations", w.advanced({**query,"ref_evidence":"target_collection_incomplete"}))
                self.assertIn("of 0 matching observations", w.advanced({**query,"ref_evidence":"count_confirmed_absence"}))
                with self.assertRaises(ValueError):
                    w.advanced({**query,"ref_evidence":"invalid"})
                detail = w.advanced({**query,"reference_detail":"119","binding":binding})
                self.assertIn("last-private-marker", detail)
                with self.assertRaises(ValueError):
                    w.advanced({**query,"workflow":"resolved","reference_detail":"0","binding":binding})
                with self.assertRaises(ValueError):
                    w.advanced({**query,"reference_detail":"120","binding":binding})
                with self.assertRaises(ValueError):
                    w.advanced({**query,"ref_offset":"150"})
                exported = w.advanced({**query,"reference_export":"1","binding":binding})
                self.assertIn("last-private-marker", exported)
                self.assertIn("role-000", exported)
                self.assertNotIn("resolved-only", exported)
                path.write_text(path.read_text() + " ")
                with self.assertRaises(ValueError):
                    w.advanced({**query,"reference_detail":"119","binding":binding})

    def test_unknown_field_patterns_preserve_exact_source_module_and_list_path(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.config_app import Workspace
        from aruba_central.central_tool import canonical
        from test_consolidation import fixture
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"1","device":"Switch","source_module":"roles",
                  "source":"r","target_module":"layer2-vlan","target":None,"status":"unresolved"}
            refs=[{**base,"path":["fields",0,"vlan"]},{**base,"path":["fields",3,"vlan"]},
                  {**base,"path":["fields","0","vlan"]},{**base,"source_module":"wlan-ssids","path":["fields",0,"vlan"]},
                  {**base,"path":["fields","[]","vlan"]}]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced(query)
                self.assertIn("Unknown reference identity patterns (4)",html)
                self.assertIn("Inspect field",html)
                detail=w.advanced({**query,"ref_source":"roles","ref_field":canonical(["fields",{"index":"*"},"vlan"])})
                self.assertIn("of 2 matching observations",detail)
                self.assertIn("Clear field filter",detail)
                exact=w.advanced({**query,"ref_source":"roles","ref_field":canonical(["fields","0","vlan"])})
                self.assertIn("of 1 matching observations",exact)

    def test_alternative_context_filters_exclude_conflicts_and_unknown_identities(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"CAMPUS_AP","scope":"1","device":"AP","source_module":"wlan-ssids",
                  "source":"test","target_module":"layer2-vlan","target":"20","status":"unresolved",
                  "path":["vlan-id-range"],"target_evidence":"target_view_unqualified"}
            refs=[{**base,"source":"positive-site","target_alternative_observations":[
                      {"context":"same_site_observation","status":"identity_observed"}]},
                  {**base,"source":"conflicting-site","target_alternative_observations":[
                      {"context":"same_site_observation","status":"individual_evidence_conflict"}]},
                  {**base,"source":"unknown-identity","target":None},
                  {**base,"source":"positive-library","target_alternative_observations":[
                      {"context":"library_definition","status":"identity_observed"}]}]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced({**query,"ref_context":"same_site_observation"})
                self.assertIn("of 1 matching observations",html)
                self.assertIn("positive-site",html)
                self.assertNotIn("conflicting-site",html)
                self.assertIn("Observed elsewhere",html)
                html=w.advanced({**query,"ref_context":"no_positive_context"})
                self.assertIn("of 1 matching observations",html)
                self.assertIn("conflicting-site",html)
                self.assertNotIn("unknown-identity",html)
                with self.assertRaises(ValueError):
                    w.advanced({**query,"ref_context":"invalid"})

    def test_set_membership_absence_worklist_remains_searchable(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"1","device":"Switch","source":"profile",
                  "source_view":"effective","target_module":"layer2-vlan","status":"not_observed",
                  "target_evidence":"count_confirmed_absence"}
            refs=[{**base,"source_module":"stp","path":["mstp",0,"mstp-vlans"],"target":str(i)} for i in range(1,101)]
            refs.append({**base,"source_module":"ethernet-interfaces","path":["switchport","native-vlan"],"target":"200"})
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced(query)
                self.assertIn("1 distinct captured set fields",html)
                self.assertIn("not a missing definition by itself",html)
                self.assertIn("of 101 matching observations",html)
                html=w.advanced({**query,"ref_semantics":"direct_or_unclassified"})
                self.assertIn("of 1 matching observations",html)
                self.assertIn("200",html)
                html=w.advanced({**query,"ref_semantics":"vlan_stp_member","ref_q":"99"})
                self.assertIn("of 1 matching observations",html)
                with self.assertRaises(ValueError):
                    w.advanced({**query,"ref_semantics":"invalid"})

    def test_role_name_review_and_exact_source_set_group(self):
        from aruba_central.review_dispositions import digest,snapshot_binding
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"1","device":"Switch","source_view":"effective",
                  "source_module":"stp","source":"stp-a","path":["mstp",0,"mstp-vlans"],
                  "target_module":"layer2-vlan","status":"not_observed","target_evidence":"count_confirmed_absence"}
            refs=[{**base,"target":str(i)} for i in range(1,100)]
            refs.append({**base,"source":"stp-b","target":"100"})
            refs.append({**base,"source_module":"roles","source":"role-a","path":["access-vlan-name"],
                         "status":"unresolved","target":None,"target_evidence":"identity_unqualified",
                         "role_vlan_name_review":{"status":"single_candidate_id","configured_name":"private-vlan"}})
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced(query)
                self.assertIn("Configured set fields (2)",html)
                self.assertIn("Inspect members",html)
                binding=digest([snapshot_binding(w,name,w.reviewed_snapshot(name)),"references"])
                group=digest([binding,("ACCESS_SWITCH","1","effective","stp","stp-b",("mstp",0,"mstp-vlans"))])
                html=w.advanced({**query,"ref_set_group":group})
                self.assertIn("of 1 matching observations",html)
                self.assertIn("Clear set field",html)
                self.assertNotIn("stp-a",html)
                html=w.advanced({**query,"ref_role_name":"single_candidate_id"})
                self.assertIn("of 1 matching observations",html)
                self.assertIn("private-vlan",html)
                self.assertIn("single candidate id",html.lower())

    def test_exact_target_filter_distinguishes_scalar_membership_and_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"1","device":"Switch","source_view":"effective",
                  "source_module":"ap-port-profiles","source":"port","path":["switchport","trunk-vlan-ranges"],
                  "target_module":"layer2-vlan","status":"unresolved","target_evidence":"target_view_unqualified"}
            refs=[{**base,"target":"10"},{**base,"target":"110"},
                  {**base,"target":None,"target_member_ranges":[[1,9],[11,99]],"target_member_count":98},
                  {**base,"target":None}]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                self.assertIn("Named targets without positive alternative evidence",w.advanced(query))
                self.assertIn("of 1 matching observations",w.advanced({**query,"ref_target":"10"}))
                self.assertIn("of 1 matching observations",w.advanced({**query,"ref_target":"11","ref_target_kind":"set"}))
                self.assertIn("of 0 matching observations",w.advanced({**query,"ref_target":"10","ref_target_kind":"set"}))
                self.assertIn("of 1 matching observations",w.advanced({**query,"ref_target_kind":"unknown"}))

    def test_named_target_group_preserves_repeated_scope_and_reason_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"CAMPUS_AP","device":"AP","source_view":"effective","source_module":"ap-port-profiles",
                  "source":"port","path":["switchport","access-vlan"],"target_module":"layer2-vlan",
                  "status":"unresolved","target_evidence":"target_view_unqualified"}
            refs=[{**base,"scope":str(i),"target":"10"} for i in range(57)]
            refs.append({**base,"scope":"Library","persona":"Library","source_view":"library","target":"10",
                         "target_evidence":"target_collection_incomplete"})
            refs.append({**base,"scope":"0","target":"110"})
            refs.append({**base,"scope":"0","target":"10","target_alternative_observations":[
                {"context":"library_definition","status":"identity_observed"}]})
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced(query)
                self.assertIn("Distinct named targets without positive alternative evidence (2)",html)
                self.assertIn("ref_target=10",html)
                html=w.advanced({**query,"ref_target":"10","ref_context":"no_positive_context","ref_target_kind":"scalar"})
                self.assertIn("of 58 matching observations",html)
                self.assertNotIn("Distinct named targets without positive alternative evidence",html)

    def test_conflict_groups_and_side_specific_type_filters(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"1","device":"Switch","source_view":"effective",
                  "source_module":"server-groups","source":"group","path":["servers",0,"server-name"],
                  "target_module":"auth-servers","target":"server","status":"conflicting_observation",
                  "source_body_conflict":True,"source_conflict_kind":"individual_missing_fields"}
            refs=[base,{**base,"path":["servers",1,"server-name"],"target_body_conflict":True,
                       "target_conflict_kind":"value_difference"}]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                query={"snapshot":name,"workflow":"references"}
                html=w.advanced(query)
                self.assertIn("Conflicting reference endpoints (2)",html)
                self.assertIn("ref_conflict_side=source",html)
                self.assertIn("ref_conflict_side=target",html)
                self.assertIn("of 2 matching observations",w.advanced({**query,"ref_conflict_side":"source","ref_conflict_kind":"individual_missing_fields"}))
                self.assertIn("of 1 matching observations",w.advanced({**query,"ref_conflict_side":"target","ref_conflict_kind":"value_difference"}))
                self.assertIn("of 0 matching observations",w.advanced({**query,"ref_conflict_side":"target","ref_conflict_kind":"individual_missing_fields"}))

    def test_reference_navigation_paging_export_and_filters_over_http(self):
        from html.parser import HTMLParser
        from urllib.parse import urljoin, urlsplit, parse_qs, urlencode
        from urllib.request import urlopen
        from urllib.error import HTTPError
        from test_management_workbench_browser import served
        class Links(HTMLParser):
            def __init__(self):
                super().__init__()
                self.links=[]
            def handle_starttag(self, tag, attrs):
                if tag == "a" and dict(attrs).get("href"):
                    self.links.append(dict(attrs)["href"])
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"3","device":"Switch A",
                  "source_view":"effective","source_module":"roles","path":["policy"],
                  "target_module":"policies","target":"policy","status":"unresolved",
                  "target_evidence":"target_collection_incomplete"}
            refs=[{**base,"source":f"role-{i:03d}"} for i in range(60)]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                with served(w) as address:
                    def get(target):
                        with urlopen(target,timeout=10) as response:
                            return response.read().decode("utf-8")
                    target=address+"advanced?"+urlencode({"snapshot":name,"workflow":"references"})
                    html=get(target)
                    parser=Links()
                    parser.feed(html)
                    def link(key,value):
                        return urljoin(address,next(h for h in parser.links if parse_qs(urlsplit(h).query).get(key)==[value]))
                    self.assertIn("role-059",get(link("ref_offset","50")))
                    self.assertIn("role-059",get(link("reference_export","1")))
                    self.assertIn("of 60 matching observations",get(link("ref_target","policy")))
                    with self.assertRaises(HTTPError) as err:
                        get(target+"&"+urlencode({f"x{i}":i for i in range(25)}))
                    self.assertEqual(err.exception.code,400)
                    with self.assertRaises(HTTPError) as err:
                        get(address+"report?"+urlencode({f"x{i}":i for i in range(17)}))
                    self.assertEqual(err.exception.code,400)

    def test_reference_filters_and_group_drilldown_on_populated_worklist(self):
        import shutil
        from urllib.parse import urlencode, parse_qs, urlsplit
        from test_management_workbench_browser import served, sync_playwright
        if not sync_playwright:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            capture=Path(directory)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            w=Workspace(directory)
            base={"persona":"ACCESS_SWITCH","scope":"3","device":"Switch A",
                  "source_view":"effective","source_module":"roles","path":["policy"],
                  "target_module":"policies","target":"policy","status":"unresolved",
                  "target_evidence":"target_collection_incomplete"}
            refs=[{**base,"source":f"role-{i:03d}"} for i in range(60)]
            with patch.object(w,"advanced_snapshot",return_value={"references":refs,"shadowed":[],"port_groups":[],"library_duplicates":[]}):
                with served(w) as address, sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                    try:
                        tab=browser.new_page(viewport={"width":1440,"height":900})
                        self.assertEqual(tab.goto(address+"advanced?"+urlencode({"snapshot":name,"workflow":"references"})).status,200)
                        form=tab.locator(".reference-filter-form")
                        self.assertEqual(form.count(),1)
                        self.assertEqual(form.locator("button[type=submit]").count(),1)
                        group=tab.locator("details").filter(has=tab.locator("summary",has_text="Distinct named targets without positive alternative evidence"))
                        self.assertEqual(group.count(),1)
                        self.assertFalse(group.evaluate("(el)=>el.open"))
                        self.assertLess(form.bounding_box()["y"],group.bounding_box()["y"])
                        group.locator(":scope > summary").click()
                        group.get_by_role("link",name="Review target",exact=True).click()
                        self.assertEqual(parse_qs(urlsplit(tab.url).query)["ref_target"],["policy"])
                        form.locator('input[name="ref_q"]').fill("role-059")
                        form.get_by_role("button",name="Filter",exact=True).click()
                        self.assertIn("of 1 matching observations",tab.locator("main").inner_text())
                        self.assertIn("role-059",tab.locator("main").inner_text())
                        tab.get_by_role("button",name="Inspect",exact=True).click()
                        inspector=tab.locator("#workspace-inspector-body")
                        inspector.get_by_text("role-059",exact=True).first.wait_for(state="visible")
                        tab.keyboard.press("Escape")
                        form.get_by_role("link",name="Reset",exact=True).click()
                        self.assertIn("of 60 matching observations",tab.locator("main").inner_text())
                        for width in (390,1440):
                            tab.set_viewport_size({"width":width,"height":900})
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    finally:
                        browser.close()
            self.assertEqual(capture.read_bytes(),original)
