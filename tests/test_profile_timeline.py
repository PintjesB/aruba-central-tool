import unittest
from copy import deepcopy
from aruba_central.profile_timeline import profile_timeline

class ProfileTimelineTests(unittest.TestCase):
    def test_exact_transition_and_gap_boundary(self):
        def capture(day,value):
            return {"captured_at":f"2026-01-0{day}T00:00:00+00:00","region":"https://example.invalid",
                    "inventory":[{"inventory":{"serial":"S"}}],"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"global"}],"modules":{}}},
                    "library":{"modules":{"roles":{"status":"list_parsed","count_confirmed":True,"profiles":{"r":{"name":"r","value":value}}}}}}
        a,b,c=capture(1,1),capture(2,2),capture(3,2)
        report=profile_timeline("c",c,[("c",c),("a",a),("b",b)],"Library","","roles","r",confirmed=True)
        self.assertEqual([r["transition"] for r in report["rows"]],["no_previous_qualified_observation","observed_evidence_change","same_observed_evidence"])
        b["region"]="other"
        report=profile_timeline("c",c,[("a",a),("b",b),("c",c)],"Library","","roles","r",confirmed=True)
        self.assertEqual(report["rows"][2]["transition"],"no_previous_qualified_observation")
        self.assertFalse(report["safe_to_apply"])

    def test_equal_timestamps_do_not_establish_change_order(self):
        a={"captured_at":"2026-01-01T00:00:00+00:00","region":"https://example.invalid",
           "inventory":[{"inventory":{"serial":"S"}}],"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"global"}],"modules":{}}},
           "library":{"modules":{"roles":{"status":"list_parsed","count_confirmed":True,"profiles":{"r":{"name":"r","value":1}}}}}}
        b=deepcopy(a);b["library"]["modules"]["roles"]["profiles"]["r"]["value"]=2
        report=profile_timeline("b",b,[("a",a),("b",b)],"Library","","roles","r",confirmed=True)
        self.assertEqual([row["transition"] for row in report["rows"]],["capture_order_unverified"]*2)
