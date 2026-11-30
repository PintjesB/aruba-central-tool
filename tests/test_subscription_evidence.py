import unittest
from aruba_central.subscription_evidence import tier_index,stream_eligibility,captured_tier
from aruba_central.inventory_explorer import inventory_rows
from test_consolidation import fixture

class SubscriptionEvidenceTests(unittest.TestCase):
    def test_tier_requires_unique_inventory_identity_and_never_exports_keys(self):
        def row(serial,tier):
            return {"inventory":{"serialNumber":serial,"tier":tier,"subscriptionKey":"PRIVATE-KEY"}}
        data={"inventory":[row("A","Advanced"),row("B","Foundation"),row("C",None),
                           row("D","unknown-private"),row("E","Advanced"),row("E","Foundation")]}
        index=tier_index(data)
        self.assertEqual(index,{"A":"advanced","B":"foundation","C":"not_reported","D":"other","E":"inventory_ambiguous"})
        choices=[("ACCESS_SWITCH","1",serial,"PRIVATE-LABEL",{"20"}) for serial in "ABCDEF"]
        report=stream_eligibility(data,choices)
        self.assertEqual(report["tier_observations"],{"advanced":1,"foundation":1,"not_reported":1,"other":1,"inventory_ambiguous":1,"inventory_missing":1})
        self.assertNotIn("PRIVATE",str(report))
        self.assertFalse(report["live_entitlement_verified"])
        self.assertEqual(report["logical_get_attempts"],0)

    def test_inventory_review_binds_tier_to_exact_serial(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        scope=next(s for s in entry["scopes"] if s["kind"]=="device")
        scope["metadata"]={"serialNumber":"A"}
        data["inventory"]=[{"inventory":{"serialNumber":"A","tier":"Advanced"}}]
        row=next(r for r in inventory_rows(data) if r["scope"]==scope["id"])
        self.assertEqual(row["subscription_tier"],"advanced")
        data["inventory"].append({"inventory":{"serialNumber":"A","tier":"Foundation"}})
        row=next(r for r in inventory_rows(data) if r["scope"]==scope["id"])
        self.assertEqual(row["subscription_tier"],"inventory_ambiguous")

    def test_exact_observed_6100_foundation_identifier(self):
        from aruba_central.subscription_evidence import normalize_tier
        data={"inventory":[{"inventory":{"serialNumber":str(i),"tier":"FOUNDATION_SWITCH_6100"}} for i in range(4)]}
        choices=[("ACCESS_SWITCH","1",str(i),"Private",{"20"}) for i in range(4)]
        self.assertEqual(stream_eligibility(data,choices)["tier_observations"],{"foundation":4})
        self.assertEqual(normalize_tier(" foundation_switch_6100 "),"foundation")
        self.assertEqual(normalize_tier("FOUNDATION_SWITCH_UNKNOWN"),"other")
        self.assertEqual(normalize_tier("ADVANCED_SWITCH_UNKNOWN"),"other")
        self.assertEqual(normalize_tier({"tier":"Foundation"}),"other")
