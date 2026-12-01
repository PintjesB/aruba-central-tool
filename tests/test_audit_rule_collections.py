import unittest
from copy import deepcopy
from test_consolidation import fixture
from aruba_central.audit_rule_collections import evaluate_collection,validate_collection
from aruba_central.audit_rule_collection_view import EXAMPLE

class AuditCollectionTests(unittest.TestCase):
    def test_bounded_reusable_collection_and_unknown_context(self):
        doc=deepcopy(EXAMPLE)
        doc["rules"] += [{**doc["rules"][0],"name":"Other","module":"unknown"}]
        result=evaluate_collection(fixture(),doc,row_limit=1)
        self.assertEqual(result["rule_states"],{"truncated":1,"context_unavailable":1})
        self.assertEqual(len(result["rules"][0]["rows"]),1)
        self.assertFalse(result["safe_to_apply"])
        doc["rules"][0]["operator"]="execute"
        with self.assertRaises(ValueError):validate_collection(doc)

    def test_portable_allowed_values_use_same_validation(self):
        doc=deepcopy(EXAMPLE)
        doc["rules"][0].update(operator="one_of",expected=[20,30])
        validate_collection(doc)
        self.assertGreater(evaluate_collection(fixture(),doc)["rules"][0]["counts"]["matches_rule"],0)
        doc["rules"][0]["expected"]=[]
        with self.assertRaises(ValueError):validate_collection(doc)

    def test_audit_history_requires_continuity_and_preserves_unknown(self):
        from aruba_central.audit_collection_history import compare_collection
        before,after=fixture(),fixture()
        for capture,time in ((before,"2026-01-01T00:00:00+00:00"),(after,"2026-01-02T00:00:00+00:00")):
            capture.update(captured_at=time,region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
            for scope in capture["results"]["ACCESS_SWITCH"]["scopes"]:
                if scope["kind"]=="device":scope["metadata"]={"serial":scope["id"]}
        with self.assertRaises(ValueError):compare_collection(before,after,EXAMPLE)
        result=compare_collection(before,after,EXAMPLE,confirmed=True)
        self.assertGreater(result["rules"][0]["transitions"]["same_literal_outcome"],0)
        self.assertFalse(result["safe_to_apply"])

    def test_history_retains_changed_and_identity_unverified_rows(self):
        from aruba_central.audit_collection_history import compare_collection
        before,after=fixture(),fixture()
        for capture,time in ((before,"2026-01-01T00:00:00+00:00"),(after,"2026-01-02T00:00:00+00:00")):
            capture.update(captured_at=time,region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
            for scope in capture["results"]["ACCESS_SWITCH"]["scopes"]:
                if scope["kind"]=="device":scope["metadata"]={"serial":scope["id"]}
        entry=after["results"]["ACCESS_SWITCH"]
        entry["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]["vlan"]=21
        entry["scopes"][3]["metadata"]["serial"]="replacement"
        result=compare_collection(before,after,EXAMPLE,confirmed=True)["rules"][0]
        rows={(r["scope"],r["identity"]):r for r in result["rows"]}
        self.assertEqual(rows["3","20"]["state"],"literal_outcome_changed")
        self.assertEqual(rows["3","20"]["direction"],"match_to_difference")
        self.assertEqual(result["directions"]["match_to_difference"],1)
        self.assertEqual(rows["3","20"]["after"]["value"],21)
        self.assertEqual(rows["4","20"]["reason"],"device_identity_unverified")

    def test_collection_review_prioritizes_presence_failures_and_unknowns(self):
        from aruba_central.audit_rule_collection_view import review_priority
        statuses=["matches_rule","field_unavailable","literal_field_not_present","does_not_match_rule","matches_literal_absence"]
        rows=[{"status":status} for status in statuses]
        self.assertEqual([r["status"] for r in sorted(rows,key=review_priority)],["literal_field_not_present","does_not_match_rule","field_unavailable","matches_rule","matches_literal_absence"])


    def test_compose_collections_preserves_originals_and_rejects_duplicate_names(self):
        from aruba_central.audit_rule_collections import compose_collections
        a,b=deepcopy(EXAMPLE),deepcopy(EXAMPLE)
        b["rules"][0]["name"]="Other VLAN"
        b["rules"][0]["expected"]=30
        result=compose_collections([a,b],"Combined")
        self.assertEqual([r["expected"] for r in result["rules"]],[20,30])
        result["rules"][0]["expected"]=99
        self.assertEqual(a["rules"][0]["expected"],20)
        with self.assertRaises(ValueError):compose_collections([a,a],"Duplicate")

    def test_ambiguous_saved_cohort_is_context_unavailable(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        scope=entry["scopes"][0]
        entry["scopes"].append(dict(scope))
        doc=deepcopy(EXAMPLE)
        doc["rules"][0]["scope"]=scope["id"]
        result=evaluate_collection(data,doc)
        self.assertEqual(result["rule_states"],{"context_unavailable":1})
        self.assertEqual(result["rules"][0]["rows"],[])
        self.assertFalse(result["safe_to_apply"])

    def test_collection_reuses_index_and_preserves_independent_rule_results(self):
        from unittest.mock import patch
        from aruba_central.destination_review import DestinationEvidence
        from aruba_central.consolidation import placement_index
        from aruba_central.config_audit_rules import audit_rule
        data=fixture()
        doc=deepcopy(EXAMPLE)
        doc["rules"][0]["scope"]="1"
        doc["rules"].append({**doc["rules"][0],"name":"Second","expected":30})
        expected=[audit_rule(data,r["persona"],r["module"],r["field"],r["operator"],r["expected"],scope=r["scope"]) for r in doc["rules"]]
        with patch("aruba_central.destination_review.DestinationEvidence",wraps=DestinationEvidence) as build, patch("aruba_central.consolidation.placement_index",wraps=placement_index) as membership:
            report=evaluate_collection(data,doc)
        self.assertEqual(build.call_count,1)
        self.assertEqual(membership.call_count,1)
        for actual,before in zip(report["rules"],expected):
            self.assertEqual(actual["rows"],before["rows"])
            self.assertEqual(actual["coverage"],before["coverage"])
            self.assertEqual(actual["counts"],before["counts"])


    def test_history_retains_coverage_when_no_rows_are_comparable(self):
        from aruba_central.audit_collection_history import compare_collection
        before,after=fixture(),fixture()
        for capture,time in ((before,"2026-01-01T00:00:00+00:00"),(after,"2026-01-02T00:00:00+00:00")):
            capture.update(captured_at=time,region="https://de1.example",inventory=[{"inventory":{"serial":"A"}}])
            for scope in capture["results"]["ACCESS_SWITCH"]["scopes"]:
                if scope["kind"]=="device":scope["metadata"]={"serial":scope["id"]}
        del after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]
        result=compare_collection(before,after,EXAMPLE,confirmed=True,row_limit=1)["rules"][0]
        self.assertEqual(result["before_state"],"truncated")
        self.assertEqual(result["before_selected"],3)
        self.assertEqual(result["before_device_evidence"]["selected_not_inspected"],2)
        self.assertEqual(result["after_state"],"context_unavailable")
        self.assertIsNone(result["after_selected"])
        self.assertIsNone(result["after_device_evidence"])
        self.assertEqual(result["transitions"],{"comparison_unqualified":1})


    def test_reusable_rule_validation_rejects_credential_fields_and_expected_objects(self):
        from aruba_central.local_audit_collections import save_collection
        import tempfile
        for changes in ({"field":"auth/client-secret"},
                        {"field":"nested/0/private-key","operator":"present","expected":None},
                        {"expected":{"nested":[{"shared-secret":"synthetic"}]}},
                        {"operator":"one_of","expected":[{"token":"synthetic"}]}):
            doc=deepcopy(EXAMPLE)
            doc["rules"][0].update(changes)
            with self.assertRaises(ValueError):validate_collection(doc)
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError):save_collection(d,doc)
        self.assertIs(validate_collection(EXAMPLE),EXAMPLE)
