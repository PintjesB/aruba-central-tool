import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.service_overlap_review import service_overlap_review, port_intersection
from aruba_central.config_app import Workspace
from test_consolidation import fixture


class ServiceOverlapReviewTests(unittest.TestCase):
    def fixture(self):
        bundle = fixture()
        profiles = {
            "A": {"name": "A", "protocol": "IP_TCP", "ports": [80, 81, 443]},
            "B": {"name": "B", "protocol": 6, "port-range": {"operator": "COMPARISON_RANGE", "min": 80, "max": 81}},
            "C": {"name": "C", "protocol": "IP_TCP", "ports": [81, 443, 444]},
            "D": {"name": "D", "protocol": "IP_TCP", "ports": [81, 80]},
            "UDP": {"name": "UDP", "protocol": "IP_UDP", "ports": [80, 81]},
            "Unknown": {"name": "Unknown", "protocol": 6, "port-range": {"min": 80}},
            "Proxy": {"name": "Proxy", "protocol": 6, "ports": [80], "http-proxy": True},
            "ALG": {"name": "ALG", "alg-service": "SIP"},
            "Protocol": {"name": "Protocol", "protocol": 47},
        }
        bundle["library"]["modules"]["net-services"] = {"status": "list_parsed", "count_confirmed": True, "profiles": profiles}
        return bundle

    def test_exact_intersections_and_unqualified_definitions(self):
        bundle = self.fixture()
        result = service_overlap_review(bundle, "Library", "")
        pairs = {(r["left"],r["right"]): r for r in result["pairs"]}
        self.assertEqual(pairs["A","B"]["relationship"], "left_contains_right")
        self.assertEqual(pairs["B","D"]["relationship"], "equal_explicit_ports")
        self.assertEqual(pairs["A","C"]["relationship"], "partial_overlap")
        self.assertEqual(pairs["A","C"]["common_ports"], [[81,81],[443,443]])
        self.assertTrue(all("UDP" not in pair and "Unknown" not in pair and "Proxy" not in pair for pair in pairs))
        defs = {r["identity"]:r["status"] for r in result["definitions"]}
        self.assertEqual(defs["Unknown"], "unqualified")
        self.assertEqual(defs["ALG"], "unqualified")
        self.assertEqual(defs["Protocol"], "protocol_only")
        self.assertFalse(result["safe_to_apply"])
        self.assertEqual(port_intersection([[1,3],[5,6]],[[3,5]]), [[3,3],[5,5]])
        self.assertTrue(service_overlap_review(bundle,"Library","",limit=1)["truncated"])

    def test_conflicting_definition_excluded(self):
        bundle = self.fixture()
        bundle["keyed_profile_details"] = {"profiles":{"Library":{"":{"net-services":{"A":{
            "library":{"status":"identity_observed","profile":{"name":"A","protocol":6,"ports":[22]}}}}}}}}
        result = service_overlap_review(bundle,"Library","")
        self.assertTrue(all(r["left"]!="A" and r["right"]!="A" for r in result["pairs"]))
        self.assertEqual(next(r["status"] for r in result["definitions"] if r["identity"]=="A"),"individual_conflict")
        # No cross-context Library fallback.
        self.assertEqual(service_overlap_review(bundle,"ACCESS_SWITCH","3")["definitions"],[])

    def test_library_navigation_and_review(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(self.fixture()))
            w = Workspace(directory)
            self.assertIn("Review service port relationships",w.library({"snapshot":name,"module":"net-services"}))
            html = w.library({"snapshot":name,"mode":"services"})
            self.assertIn("Explicit port-set relationships",html)
            self.assertIn("Equal explicit ports",html)
            self.assertIn("Trace consumers",html)
            self.assertIn("Missing operators",html)


    def test_numeric_protocol_only_relationships_and_ambiguous_scopes(self):
        bundle=self.fixture()
        view=bundle["library"]["modules"]["net-services"]
        view["profiles"].update({"Same":{"name":"Same","protocol":47},
                                 "Different":{"name":"Different","protocol":50},
                                 "TCP without ports":{"name":"TCP without ports","protocol":6}})
        result=service_overlap_review(bundle,"Library","")
        self.assertEqual([(r["left"],r["right"],r["ip_protocol_number"]) for r in result["protocol_pairs"]],
                         [("Protocol","Same",47)])
        self.assertFalse(result["protocol_pairs"][0]["behavior_verified"])
        self.assertTrue(service_overlap_review(bundle,"Library","",comparison_limit=0)["protocol_truncated"])
        entry=bundle["results"]["ACCESS_SWITCH"]
        entry["modules"]["net-services"]={"scope_results":[{"scope":"3","effective_view":view}]}
        entry["scopes"].append(next(s for s in entry["scopes"] if s["id"]=="3"))
        ambiguous=service_overlap_review(bundle,"ACCESS_SWITCH","3")
        self.assertEqual(ambiguous["collection_status"],"ambiguous_scope")
        self.assertFalse(ambiguous["definitions"])


    def test_individual_only_service_is_retained_but_not_compared(self):
        bundle=self.fixture()
        view=bundle["library"]["modules"]["net-services"]
        view["count_confirmed"]=False
        bundle["keyed_profile_details"]={"profiles":{"Library":{"":{"net-services":{"Keyed":{"library":{
            "status":"identity_observed","profile":{"name":"Keyed","protocol":6,"ports":[80]}}}}}}}}
        report=service_overlap_review(bundle,"Library","")
        row=next(r for r in report["definitions"] if r["identity"]=="Keyed")
        self.assertEqual(row["status"],"individual_only")
        self.assertEqual(row["individual_definition"]["ports"],[80])
        self.assertFalse(any("Keyed" in (r["left"],r["right"]) for r in report["pairs"]))
        view["count_confirmed"]=True
        row=next(r for r in service_overlap_review(bundle,"Library","")["definitions"] if r["identity"]=="Keyed")
        self.assertEqual(row["status"],"individual_conflict")
