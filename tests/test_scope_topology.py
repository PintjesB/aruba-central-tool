import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.scope_topology import scope_topology
from aruba_central.config_app import Workspace

class ScopeTopologyTests(unittest.TestCase):
    def test_scope_focus_retains_known_and_unknown_membership(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        entry["scopes"][2]["metadata"]={"siteId":2}
        result=scope_topology(data,"ACCESS_SWITCH",selected="3")
        self.assertEqual({n["id"] for n in result["nodes"]},{"1","2","3"})
        self.assertEqual(result["counts"],{"observed_membership":2,"unverified":2})
        entry["scopes"].append({"id":"2","kind":"site","name":"Duplicate"})
        result=scope_topology(data,"ACCESS_SWITCH",selected="3")
        self.assertIsNone(next(r for r in result["edges"] if r["kind"]=="site")["target"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).scopes({"snapshot":name,"mode":"topology","persona":"ACCESS_SWITCH"})
            self.assertIn("Configuration topology",html)
            self.assertIn("Membership evidence",html)

    def test_focused_ancestor_reports_uncertain_recipients(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        result=scope_topology(data,"ACCESS_SWITCH",selected="2")
        self.assertEqual([d["id"] for d in result["cohort"]["known"]],["3"])
        self.assertEqual(len(result["cohort"]["uncertain"]),2)
        self.assertFalse(result["safe_to_apply"])

    def test_scope_focus_links_to_exact_cohort_review(self):
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            html=Workspace(d).scopes({"snapshot":name,"mode":"topology","persona":"ACCESS_SWITCH","selected":"2"})
            from html.parser import HTMLParser
            from urllib.parse import urlsplit,parse_qs
            class Links(HTMLParser):
                def __init__(self):super().__init__();self.urls=[]
                def handle_starttag(self,tag,attrs):
                    if tag=="a":self.urls.append(parse_qs(urlsplit(dict(attrs).get("href","")).query))
            parser=Links();parser.feed(html)
            self.assertTrue(any(q.get("mode")==["audit-rules"] and q.get("scope")==["2"] for q in parser.urls))
            self.assertTrue(any(q.get("mode")==["vlan-lifecycle"] and q.get("cohort")==["2"] for q in parser.urls))
            self.assertTrue(any(q.get("mode")==["cohort"] and q.get("cohort")==["2"] for q in parser.urls))

    def test_assignment_counts_distinguish_identities_and_conflicting_records(self):
        data=fixture()
        row={"scope-id":"2","device-function":"ACCESS_SWITCH","profile-type":"roles","profile-instance":"r"}
        data["library"]["assignments"]={"rows":[row,dict(row),{**row,"description":"different"}]}
        node=next(n for n in scope_topology(data,"ACCESS_SWITCH")["nodes"] if n["id"]=="2")
        self.assertEqual(node["assignments"],3)
        self.assertEqual(node["assignment_identities"],1)
        self.assertEqual(node["conflicting_assignment_identities"],1)
        data["results"]["ACCESS_SWITCH"]["scopes"].append({"id":"2","kind":"site","name":"Duplicate"})
        report=scope_topology(data,"ACCESS_SWITCH",selected="2")
        self.assertEqual(report["cohort"]["scope_state"],"ambiguous_scope")
        self.assertEqual(report["cohort"]["known"],[])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).scopes({"snapshot":name,"mode":"topology","persona":"ACCESS_SWITCH","selected":"2"})
            self.assertIn("This scope ID is ambiguous",html)
            self.assertNotIn("Audit this cohort",html)
