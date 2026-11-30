import unittest
from aruba_central.live_plan_evidence import compare_read,selected_families,scope_signature

class LivePlanEvidenceTests(unittest.TestCase):
    def test_count_and_annotation_drift_are_independent(self):
        a={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:inherited":True}}}}
        b={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:inherited":False}}}}
        self.assertEqual(compare_read(a,a),"observed_unchanged")
        self.assertEqual(compare_read(a,b),"observed_drift")
        self.assertEqual(compare_read(a,{**a,"count_confirmed":False}),"collection_unqualified")
    def test_selected_families_include_supported_prerequisites(self):
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles","destination_prerequisites":{"references":[{"target_module":"layer2-vlan"},{"target_module":"unadapted"}]}}]}
        self.assertEqual(selected_families(plan),[("ACCESS_SWITCH","layer2-vlan"),("ACCESS_SWITCH","roles")])
    def test_duplicate_serials_block(self):
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"device","metadata":{"serialNumber":"S"}},{"id":"3","kind":"device","metadata":{"serialNumber":"S"}}]
        with self.assertRaises(ValueError):scope_signature(scopes)
