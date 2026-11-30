import json
import unittest
from unittest.mock import Mock,patch
from aruba_central.remaining_gap_qualification import metadata_shape,saved_gap_evidence,local_empty_followup


class RemainingGapTests(unittest.TestCase):
    def fixture(self):
        empty={"status":"empty_object","profiles":{},"raw":{}}
        partial={"status":"list_parsed","profiles":{"PRIVATE":{"name":"PRIVATE"}},"raw":{"PRIVATE-LIST":[{"name":"PRIVATE"}],
                 "metadata":{"count":1,"total":2,"count_objects_in_module":{"LOCAL":2,"PRIVATE-KEY":"SECRET"}}},
                 "pagination_status":"request_failed","http_error":400}
        return {"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device",
            "metadata":{"serialNumber":"PRIVATE"}}],"modules":{
            "system-info":{"scope_results":[{"scope":"3","scope_kind":"device","local_view":partial}]},
            "roles":{"scope_results":[{"scope":"3","scope_kind":"device","local_view":dict(empty)}]},
            "aaa-profile":{"scope_results":[{"scope":"3","scope_kind":"device","local_view":dict(empty)}]}}}},
            "library":{"modules":{"roles":dict(empty)}}}

    def test_saved_metadata_shapes_preserve_counts_and_omit_private_values(self):
        bundle=self.fixture()
        with patch("aruba_central.workbench_sprint_acceptance.prospective_sample",return_value={"contexts":0}):
            report=saved_gap_evidence(bundle)
        partial=next(r for r in report["device_collection_shapes"] if r["module"]=="system-info")
        self.assertEqual(partial["pagination"],"request_failed")
        self.assertEqual(partial["raw"]["counts"]["objects.LOCAL"]["value"],2)
        self.assertEqual(partial["http_error"],400)
        self.assertEqual(report["central_api_requests"],0)
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertNotIn("SECRET",json.dumps(report))

    def test_local_empty_reads_only_unobserved_alternate(self):
        bundle=self.fixture()
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        modules["roles"]["scope_results"][0]["local_view"]["alternate_raw"]={}
        client=Mock(base=bundle["region"])
        client.get.return_value={"metadata":{"count_objects_in_module":{"ANY":0,"LOCAL":0}}}
        result=local_empty_followup(client,bundle,bundle["results"],"ACCESS_SWITCH","3")
        client.get.assert_called_once()
        rows={r["module"]:r for r in result["rows"]}
        self.assertEqual(rows["roles"]["source"],"saved_alternate")
        self.assertFalse(rows["roles"]["local_count_qualified"])
        self.assertTrue(rows["aaa-profile"]["local_count_qualified"])
        self.assertEqual(rows["aaa-profile"]["qualified_local_profiles"],0)
        self.assertFalse(result["safe_to_apply"])
        client.change.assert_not_called()

    def test_invalid_metadata_count_does_not_export_value(self):
        report=metadata_shape({"metadata":{"count":True,"offset":"PRIVATE"}},"name")
        self.assertEqual(report["counts"]["count"]["state"],"unqualified")
        self.assertIsNone(report["counts"]["offset"]["value"])
        self.assertNotIn("PRIVATE",json.dumps(report))
