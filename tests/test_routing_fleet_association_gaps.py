import unittest
from aruba_central.access_fleet_view import fleet_rows,fleet_view
from test_routing_review import fixture

class RoutingFleetAssociationTests(unittest.TestCase):
    def test_routing_association_counts_are_not_inferred_from_profile_counts(self):
        bundle=fixture()
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        profiles=modules["vlan-interfaces"]["scope_results"][0]["effective_view"]["profiles"]
        profiles["vlan10"].update({"vrf-forwarding":"default","ip-access-group-in":"missing"})
        profiles["vlan20"]["vrf-forwarding"]="missing"
        row=fleet_rows(bundle,"ACCESS_SWITCH","routing")[0]
        self.assertEqual(row["association_gaps"],{"vrf":{"observations":2,"review":1},"policy":{"observations":1,"review":1}})
        self.assertEqual(fleet_rows(bundle,"ACCESS_SWITCH","routing","bgp")[0]["association_gaps"]["vrf"],{"observations":0,"review":0})
        html=fleet_view("/","capture",bundle,"ACCESS_SWITCH","routing")
        self.assertIn("VRF references to review",html)
        self.assertIn("SVI policy references to review",html)
