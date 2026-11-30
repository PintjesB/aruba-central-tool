import unittest
from copy import deepcopy
from aruba_central.preflight_evidence import compare_profile_evidence
from test_consolidation import fixture

class PreflightReadQualificationTests(unittest.TestCase):
    def test_unchanged_status_and_body_do_not_hide_read_drift(self):
        a=fixture()
        a["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"3":{"layer2-vlan":{"20":{"effective":{
            "status":"request_rejected","http_error":403}}}}}}}
        b=deepcopy(a)
        b["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"]["3"]["layer2-vlan"]["20"]["effective"]["http_error"]=404
        view=b["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]
        view["rejected_rows"]=1
        changes=compare_profile_evidence(a,b,"ACCESS_SWITCH","layer2-vlan","20",False)
        row=next(r for r in changes if r["scope"]=="3" and r["view"]=="effective")
        self.assertEqual(row["before"]["profiles"]["20"]["individual_qualification"]["http_error"],403)
        self.assertEqual(row["after"]["profiles"]["20"]["individual_qualification"]["http_error"],404)
        self.assertTrue(any(r["after"].get("collection_qualification",{}).get("rejected_rows")==1 for r in changes))


    def test_literal_scope_metadata_presence_and_platform_drift(self):
        before=fixture()
        after=deepcopy(before)
        after["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"collectionId":None,"firmwareVersion":"new"}
        changes=compare_profile_evidence(before,after,"ACCESS_SWITCH","layer2-vlan","20",False)
        row=next(r for r in changes if r["scope"]=="3" and r["view"]=="scope")
        self.assertNotIn("collectionId",row["before"]["membership"])
        self.assertIsNone(row["after"]["membership"]["collectionId"])
        self.assertEqual(row["after"]["membership"]["firmwareVersion"],"new")

    def test_private_cli_manifest_accepts_standalone_and_wrapped_selection(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.plan_preflight import load_private_manifest
        manifest={"schema":1,"kind":"consolidation_selection","snapshot":"capture",
                  "snapshot_binding":"binding","selections":[{"id":"a","destination":None}]}
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/"preview.json"
            for payload in (manifest,{"selection_manifest":manifest,"untrusted_results":{"safe_to_apply":True}}):
                p.write_text(json.dumps(payload),encoding="utf-8-sig")
                self.assertEqual(load_private_manifest(p),manifest)
            p.write_text("{}")
            with self.assertRaises(ValueError):
                load_private_manifest(p)
