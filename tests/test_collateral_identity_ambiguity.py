import unittest
from copy import deepcopy
from aruba_central.remediation_collateral import collateral_review

class CollateralIdentityTests(unittest.TestCase):
    def test_repeated_scope_or_serial_never_qualifies_unchanged_collateral(self):
        scope={"id":"1","kind":"device","metadata":{"serial":"S"}}
        view={"status":"list_parsed","profiles":{},"count_confirmed":True}
        a={"results":{"ACCESS_SWITCH":{"scopes":[scope],"modules":{"roles":{"scope_results":[{"scope":"1","effective_view":view}]}}}}}
        for duplicate in ({**scope,"name":"duplicate"},{**scope,"id":"2"}):
            b=deepcopy(a)
            b["results"]["ACCESS_SWITCH"]["scopes"].append(duplicate)
            report=collateral_review(a,b,"roles",{})
            self.assertEqual(report["counts"].get("unchanged_count_confirmed_pairs",0),0)
            self.assertEqual(next(r for r in report["records"] if r["scope"]=="1")["status"],"device_identity_unverified")
