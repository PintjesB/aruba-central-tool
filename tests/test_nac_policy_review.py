import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.nac_authorization import policy_review
from aruba_central.nac_binding_review import nac_bindings
from aruba_central.nac_policy_review import policy_context
from aruba_central.nac_review import nac_review
from aruba_central.review_dispositions import snapshot_binding
from test_consolidation import fixture
from test_nac_authorization import captured, radius


def policy_fixture():
    bundle = fixture()
    def rule(position, value, tag):
        return {"position":position,"enable":True,"conditions":{"condition":[{"condition-group":[{"value":tag}]}]},
                "enf-profile":radius(("ATTR_VLAN_ID",value))}
    bundle["nac_configuration"] = {"static-tag":captured({"t1":{"name":"Office"},"t2":{"name":"Other"}}),
        "authz-policies":captured({"p":{"name":"Devices","position":1,"enable":True,
            "default-enf-profile":radius(("ATTR_VLAN_ID","100")),
            "rule":[rule(3,"20","Office"),rule(1,"30","Other")]}})}
    return bundle


class NACPolicyWorkbenchTests(unittest.TestCase):
    def test_original_rule_occurrence_and_default_are_distinct(self):
        bundle = policy_fixture()
        authorization = policy_review(bundle)
        bindings = nac_bindings(bundle,nac_review(bundle),authorization)
        self.assertEqual([r["captured_index"] for r in authorization["policies"][0]["rules"]],[1,0])
        first = policy_context(authorization,bindings,"p","0")
        self.assertEqual([r["value"] for r in first["vlans"]],["20"])
        self.assertEqual([r["tag_candidates"] for r in first["conditions"]],[["t1"]])
        self.assertEqual([r["value"] for r in policy_context(authorization,bindings,"p")["vlans"]],["100"])
        self.assertFalse(first["safe_to_apply"])
        for invalid in ("-1","1.0","99",""):
            with self.assertRaises(ValueError):
                policy_context(authorization,bindings,"p",invalid)
        with self.assertRaises(ValueError):
            policy_context(authorization,bindings,"missing")

    def test_snapshot_bound_navigation_and_stale_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            path = Path(directory)/name
            path.write_text(json.dumps(policy_fixture()))
            w = Workspace(directory)
            binding = snapshot_binding(w,name,w.reviewed_snapshot(name))
            query = {"snapshot":name,"binding":binding,"policy":"p"}
            overview = w.nac({"snapshot":name})
            self.assertIn("policy=p",overview)
            self.assertIn("binding="+binding,overview)
            tag = w.nac({"snapshot":name,"tag":"t1"})
            self.assertIn("rule=0",tag)
            html = w.nac({**query,"rule":"0"})
            self.assertIn("Rule context: captured #1",html)
            self.assertIn("Tag condition value observations",html)
            self.assertIn("tag=t1",html)
            self.assertNotIn("tag=t2",html)
            self.assertIn("Policy default",w.nac(query))
            with self.assertRaises(ValueError):
                w.nac({"snapshot":name,"policy":"p","rule":"0"})
            path.write_text(path.read_text()+" ")
            with self.assertRaises(ValueError):
                w.nac({**query,"rule":"0"})

    def test_nac_overview_worklist_navigation_is_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(policy_fixture()))
            html=Workspace(directory).nac({"snapshot":name})
            for anchor in ("nac-registrations","nac-policies","nac-tags","nac-vlan","nac-roles","nac-services"):
                self.assertIn('href="#'+anchor+'"',html)
                self.assertIn('id="'+anchor+'"',html)
            self.assertNotIn('<summary>Duplicate registration identities</summary>',html)
            self.assertNotIn('href="#nac-authentication"',html)
            self.assertNotIn("Review condition differences",html)
            self.assertNotIn("Authorization limits and private report",html)
            self.assertIn("Full private NAC report",html)
            self.assertIn("Count-confirmed policy order",html)
            self.assertIn('<section id="nac-services"><h2>Service inventory</h2>',html)
            self.assertIn("policy=p",html)

