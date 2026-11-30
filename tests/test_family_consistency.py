import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.family_consistency import family_consistency
from aruba_central.config_app import Workspace

class FamilyConsistencyTests(unittest.TestCase):
    def test_literal_variants_keep_missing_evidence_separate(self):
        data=fixture()
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",keyword="10")
        self.assertEqual(report["total"],1)
        row=report["rows"][0]
        self.assertEqual(len(row["variants"]),2)
        self.assertEqual(row["states"],{"definition_observed":2,"unqualified":1})
        self.assertEqual(row["other_observations"],[{"device":"5","state":"unqualified","collection_status":"empty_object","individual_status":"not_collected"}])
        self.assertFalse(report["safe_to_apply"])
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",cohort="2",keyword="10")
        self.assertEqual(report["devices"],1)
        self.assertEqual(report["uncertain_membership"],2)
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).assessment({"snapshot":name,"mode":"consistency","persona":"ACCESS_SWITCH","module":"layer2-vlan"})
            self.assertIn("Captured consistency evidence",html)

    def test_variant_difference_requires_qualified_current_window_devices(self):
        from aruba_central.family_consistency import compare_variants
        data=fixture()
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",keyword="10")
        diff=compare_variants(data,"ACCESS_SWITCH","layer2-vlan",report,"10","3","4")
        self.assertTrue(diff["fields"])
        self.assertFalse(diff["safe_to_apply"])
        with self.assertRaises(ValueError):
            compare_variants(data,"ACCESS_SWITCH","layer2-vlan",report,"10","3","5")

    def test_template_link_retains_exact_variant_and_cohort(self):
        from html.parser import HTMLParser
        from urllib.parse import urlsplit,parse_qs
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).assessment({"snapshot":name,"mode":"consistency","persona":"ACCESS_SWITCH","module":"layer2-vlan","cohort":"2","keyword":"10"})
            class Links(HTMLParser):
                def __init__(self):super().__init__();self.links=[]
                def handle_starttag(self,tag,attrs):
                    if tag=="a":self.links.append(parse_qs(urlsplit(dict(attrs).get("href","")).query))
            parser=Links();parser.feed(html)
            self.assertTrue(any(q.get("mode")==["profile-template"] and q.get("source_scope")==["3"] and q.get("identity")==["10"] and q.get("cohort")==["2"] and q.get("module")==["layer2-vlan"] for q in parser.links))
