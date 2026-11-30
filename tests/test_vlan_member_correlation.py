import unittest
from aruba_central.vlan_member_correlation import fresh_correlation

def record(module,profiles):
    return {"module":module,"effective":{"after_status":"list_parsed","count_confirmed":True,"fresh_profiles":profiles}}

class CorrelationTests(unittest.TestCase):
    def test_literal_identity_and_missing_evidence(self):
        records=[record("ethernet-interfaces",{"1/1/1":{"name":"1/1/1","switchport":{"access-vlan":20}},"1/1/2":{"name":"1/1/2","switchport":{"access-vlan":20}}})]
        monitor={"status":"observed","fields":{"taggedPorts":[],"untaggedPorts":["1/1/1","1/1/3"]},"may_be_truncated":False}
        result=fresh_correlation("ACCESS_SWITCH","3","20",records,monitor)
        rows={r["identity"]:r["state"] for r in result["interface_evidence"]}
        self.assertEqual(rows,{"1/1/1":"configured_reference_and_reported","1/1/2":"configured_reference_not_reported","1/1/3":"reported_without_exact_config_identity"})
        self.assertFalse(result["forwarding_verified"])
        monitor["fields"]["taggedPorts"]=[{"name":"1/1/2"}]
        result=fresh_correlation("ACCESS_SWITCH","3","20",records,monitor)
        self.assertEqual(result["interface_evidence"][1]["state"],"monitoring_unqualified")
        self.assertEqual(result["collections"]["portchannels"]["status"],"not_collected")

    def test_ambiguous_names_never_merge(self):
        records=[record(m,{"lag1":{"name":"lag1","switchport":{"access-vlan":20}}}) for m in ("ethernet-interfaces","portchannels")]
        result=fresh_correlation("ACCESS_SWITCH","3","20",records,{"status":"observed","fields":{"taggedPorts":["lag1"],"untaggedPorts":[]}})
        self.assertEqual(result["interface_evidence"][0]["state"],"ambiguous_identity")
