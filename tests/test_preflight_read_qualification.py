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
