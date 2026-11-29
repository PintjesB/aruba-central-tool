import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.wireless_review import wireless_review
from aruba_central.config_app import Workspace
from aruba_central.advanced_review import advanced_analysis


def fixture():
    def captured(profiles):
        return {"status":"list_parsed","count_confirmed":True,"profiles":profiles}
    wlan={"ssid":"Office","default-role":"employee","auth-server-group":"radius"}
    empty=captured({})
    return {"schema":1,"kind":"configuration_audit","results":{"CAMPUS_AP":{
        "scopes":[{"id":"1","kind":"device","name":"AP1"},{"id":"2","kind":"device","name":"AP2"}],
        "modules":{"wlan-ssids":{"scope_results":[
            {"scope":"1","scope_kind":"device","local_view":empty,"effective_view":captured({"Office":wlan})},
            {"scope":"2","scope_kind":"device","local_view":empty,"effective_view":captured({"Office":{**wlan,"default-role":"other"}})}]},
            "roles":{"scope_results":[{"scope":"1","scope_kind":"device","local_view":empty,"effective_view":captured({"employee":{"name":"employee"}})}]},
            "server-groups":{"scope_results":[{"scope":"1","scope_kind":"device","local_view":empty,"effective_view":captured({})}]}}}}}


class WirelessReviewTests(unittest.TestCase):
    def test_exact_ap_context_and_access_reference_qualification(self):
        bundle=fixture()
        refs=advanced_analysis(bundle)["references"]
        report=wireless_review(bundle,"CAMPUS_AP","1",refs)
        row=report["rows"][0]
        self.assertEqual(row["comparison"],"effective_only_count_confirmed")
        self.assertEqual({r["target"]:r["status"] for r in row["references"]},{"employee":"observed","radius":"not_observed"})
        self.assertTrue(all(r["scope"]=="1" for r in row["references"]))
        self.assertFalse(report["client_authorization_verified"])
        self.assertFalse(report["safe_to_apply"])
        with self.assertRaises(ValueError):
            wireless_review(bundle,"CAMPUS_AP","999",refs)

    def test_individual_only_and_duplicate_capture_not_assumed_effective(self):
        bundle=fixture()
        bundle["keyed_profile_details"]={"profiles":{"CAMPUS_AP":{"1":{"wlan-ssids":{
            "Guest":{"effective":{"status":"identity_observed","profile":{"ssid":"Guest"}}}}}}}}
        records=bundle["results"]["CAMPUS_AP"]["modules"]["wlan-ssids"]["scope_results"]
        records[0]["effective_view"]["count_confirmed"]=False
        report=wireless_review(bundle,"CAMPUS_AP","1",[])
        self.assertEqual(next(r for r in report["rows"] if r["identity"]=="Guest")["evidence"]["effective"]["state"],"individual_only")
        records.append(records[0])
        report=wireless_review(bundle,"CAMPUS_AP","1",[])
        self.assertEqual(report["collection_records"],2)
        self.assertEqual(report["rows"][0]["evidence"]["effective"]["state"],"ambiguous_collection")

    def test_wireless_review_renders_exact_ssid_and_dependency_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            html=w.scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","device":"1","identity":"Office"})
            self.assertIn("Wireless access review",html)
            self.assertIn("Direct access references",html)
            self.assertIn("Trace downstream access dependencies",html)
            self.assertIn("radius",html)
            self.assertIn("Access dependency collection coverage",html)
            self.assertNotIn("other</",html)

    def test_duplicate_collections_retain_all_identities_and_report_ambiguity(self):
        bundle=fixture()
        records=bundle["results"]["CAMPUS_AP"]["modules"]["wlan-ssids"]["scope_results"]
        records.append({"scope":"1","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{"Guest":{"ssid":"Guest"}}}})
        report=wireless_review(bundle,"CAMPUS_AP","1",[])
        self.assertEqual({r["identity"] for r in report["rows"]},{"Office","Guest"})
        self.assertEqual(report["views"]["effective"]["state"],"ambiguous_collection")
        self.assertFalse(report["views"]["effective"]["count_confirmed"])
        self.assertTrue(all(r["evidence"]["effective"]["state"]=="ambiguous_collection" for r in report["rows"]))


    def test_downstream_chain_stops_at_missing_target_and_never_uses_other_ap(self):
        from aruba_central.wireless_review import wireless_access_chain
        bundle=fixture()
        modules=bundle["results"]["CAMPUS_AP"]["modules"]
        modules["server-groups"]["scope_results"][0]["effective_view"]["profiles"]["radius"]={"name":"radius","servers":[{"server-name":"primary"}]}
        modules["auth-servers"]={"scope_results":[{"scope":"2","effective_view":{"status":"list_parsed","profiles":{"primary":{"name":"primary"}}}}]}
        refs=advanced_analysis(bundle)["references"]
        report=wireless_access_chain(bundle,"CAMPUS_AP","1","Office",refs)
        self.assertIn(("server-groups","radius"),{(p["module"],p["identity"]) for p in report["paths"]})
        self.assertTrue(any(p["unqualified_edge"]["target"]=="primary" for p in report["boundaries"]))
        self.assertNotIn(("auth-servers","primary"),{(p["module"],p["identity"]) for p in report["paths"]})
        self.assertFalse(report["client_authorization_verified"])
        self.assertTrue(wireless_access_chain(bundle,"CAMPUS_AP","1","Office",refs,limit=0)["truncated"])
        modules["wlan-ssids"]["scope_results"].append(modules["wlan-ssids"]["scope_results"][0])
        self.assertFalse(wireless_access_chain(bundle,"CAMPUS_AP","1","Office",refs)["paths"])
