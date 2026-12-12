import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.assignment_matrix import assignment_matrix
from aruba_central.config_app import Workspace

class AssignmentMatrixTests(unittest.TestCase):
    def test_exact_library_visibility_and_unknown_are_distinct(self):
        data=fixture()
        report=assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan")
        row=next(r for r in report["rows"] if r["identity"]=="30")
        self.assertEqual([c["state"] for c in row["cells"]],["matching_body","matching_body","unqualified"])
        self.assertFalse(report["safe_to_apply"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            self.assertIn("Profile × device evidence",Workspace(d).library({"snapshot":name,"mode":"assignment-matrix"}))

    def test_filter_before_pagination(self):
        report=assignment_matrix(fixture(),"ACCESS_SWITCH","layer2-vlan",profile_filter="30",device_filter="3")
        self.assertEqual(report["profile_total"],1)
        self.assertEqual([r["identity"] for r in report["rows"]],["30"])
        self.assertEqual([d["id"] for d in report["devices"]],["3"])
        self.assertGreater(report["all_devices"],report["device_total"])

    def test_cohort_keeps_unknown_membership_separate(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        report=assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan",cohort="2")
        self.assertEqual([d["id"] for d in report["devices"]],["3"])
        self.assertEqual(report["uncertain_membership"],2)
        with self.assertRaises(ValueError):assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan",cohort="unknown")

    def test_matrix_pagination_retains_cohort_and_filters(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).library({"snapshot":name,"mode":"assignment-matrix","persona":"ACCESS_SWITCH","module":"layer2-vlan","cohort":"2","profile_filter":"30","offset":"20"})
            from html.parser import HTMLParser
            from urllib.parse import urlsplit,parse_qs
            class Links(HTMLParser):
                def __init__(self):super().__init__();self.links=[]
                def handle_starttag(self,tag,attrs):
                    if tag=="a":self.links.append(dict(attrs).get("href",""))
            parser=Links();parser.feed(html)
            links=[parse_qs(urlsplit(href).query) for href in parser.links]
            self.assertTrue(any(q.get("mode")==["assignment-matrix"] and q.get("offset")==["0"] and q.get("cohort")==["2"] and q.get("profile_filter")==["30"] for q in links))


    def test_summary_reflects_only_displayed_device_window(self):
        report=assignment_matrix(fixture(),"ACCESS_SWITCH","layer2-vlan",profile_filter="30",device_limit=2)
        row=report["rows"][0]
        self.assertEqual(row["states"],{"matching_body":2})
        self.assertEqual(report["device_total"],3)
        report=assignment_matrix(fixture(),"ACCESS_SWITCH","layer2-vlan",profile_filter="30",device_offset=2)
        self.assertEqual(report["rows"][0]["states"],{"unqualified":1})

    def test_assignment_review_only_expands_the_visible_matrix_window(self):
        from unittest.mock import patch
        from aruba_central.vlan_operational_review import vlan_operational_review
        data = fixture()
        data["library"]["assignments"]["rows"] = [
            {"profile-type": "layer2-vlan", "profile-instance": identity, "device-function": "ACCESS_SWITCH",
             "scope-id": "1"} for identity in ("30", "40")
        ]
        with patch("aruba_central.vlan_operational_review.vlan_operational_review",
                   wraps=vlan_operational_review) as review:
            report = assignment_matrix(data, "ACCESS_SWITCH", "layer2-vlan", profile_filter="30", device_limit=1)
        review.assert_called_once_with(data, "ACCESS_SWITCH", "3", "30")
        self.assertEqual(report["rows"][0]["cells"][0]["assignments"],
                         [{"scope": "1", "state": "matching_source_unverified"}])
