"""Saved Standards must not use a wrong, incomplete, or ambiguous observation."""
from copy import deepcopy
import unittest

from aruba_central.configuration_history import reference_compliance
from aruba_central.field_standards import baseline_field_options
from test_configuration_history import snapshot


PERSONA = "ACCESS_SWITCH"
MODULE = "layer2-vlan"
RULE = {"module": MODULE, "identity": "20", "path": ["name"], "value": "Office"}


def rows(bundle):
    return bundle["results"][PERSONA]["modules"][MODULE]["scope_results"]


def scopes(bundle):
    return bundle["results"][PERSONA]["scopes"]


def target(bundle, *, rules=None):
    return reference_compliance(bundle, PERSONA, MODULE, "3", "4", field_rules=rules)["findings"][0]


class StandardSelectorTests(unittest.TestCase):
    def test_partial_target_list_cannot_prove_field_profile_absence(self):
        for partial, outcome, observation in (
            (True, "verification_required", "presence_unverified"),
            (False, "differences_observed", "field_profile_absent"),
        ):
            with self.subTest(partial=partial):
                bundle = snapshot()
                view = rows(bundle)[-1]["effective_view"]
                view["profiles"].clear()
                if partial:
                    view["pagination_status"] = "request_failed"
                result = target(bundle, rules=[RULE])
                self.assertEqual(result["status"], outcome)
                self.assertEqual(result["differences"][0]["status"], observation)
                self.assertIs(result["has_gaps"], partial)

    def test_frozen_field_rule_requires_the_same_observed_baseline_value(self):
        for mismatch in ("wrong-value", "wrong-identity", "missing-field", "missing-profile"):
            with self.subTest(mismatch=mismatch):
                bundle = snapshot()
                ref = rows(bundle)[1]["effective_view"]["profiles"]
                ref["30"] = {"vlan": 30, "name": "Unrelated baseline observation"}
                if mismatch == "wrong-value":
                    ref["20"]["name"] = "Different reference"
                if mismatch == "wrong-identity":
                    ref["20"]["vlan"] = 21
                if mismatch == "missing-field":
                    ref["20"].pop("name")
                if mismatch == "missing-profile":
                    ref.pop("20")
                result = target(bundle, rules=[RULE])
                self.assertEqual(result["status"], "verification_required")
                self.assertTrue(result["has_gaps"])

    def test_scope_kind_and_numeric_observation_aliases_do_not_prove_a_match(self):
        for index in (1, 2):
            for case in ("site", "numeric-first", "numeric-last"):
                with self.subTest(index=index, case=case):
                    bundle = snapshot()
                    if case == "site":
                        rows(bundle)[index]["scope_kind"] = "site"
                    else:
                        row = deepcopy(rows(bundle)[index])
                        row["scope"] = int(row["scope"])
                        rows(bundle).insert(0 if case == "numeric-first" else len(rows(bundle)), row)
                    for rules in (None, [RULE]):
                        result = target(bundle, rules=rules)
                        self.assertEqual(result["status"], "verification_required")
                        self.assertTrue(result["has_gaps"])

    def test_inventory_alias_is_neither_a_direct_nor_grouped_qualified_target(self):
        bundle = snapshot()
        scopes(bundle).append({**deepcopy(scopes(bundle)[3]), "id": 4})
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            target(bundle)
        group = reference_compliance(bundle, PERSONA, MODULE, "3", "2")
        self.assertEqual(group["target_count"], 0)
        self.assertEqual(group["unknown_membership"], 2)
        self.assertEqual({row["scope"] for row in group["findings"]}, {"4", "5"})
        self.assertTrue(all(row["status"] == "membership_unverified" for row in group["findings"]))

    def test_baseline_field_options_do_not_offer_an_ambiguous_or_misaddressed_view(self):
        for case in ("numeric-alias", "wrong-kind", "wrong-profile", "keyed-conflict"):
            with self.subTest(case=case):
                bundle = snapshot()
                if case == "numeric-alias":
                    rows(bundle).append({**deepcopy(rows(bundle)[1]), "scope": 3})
                if case == "wrong-kind":
                    rows(bundle)[1]["scope_kind"] = "site"
                if case == "wrong-profile":
                    rows(bundle)[1]["effective_view"]["profiles"]["20"]["vlan"] = 21
                if case == "keyed-conflict":
                    bundle["keyed_profile_details"] = {"profiles": {PERSONA: {"3": {MODULE: {"20": {
                        "effective": {"status": "identity_observed", "profile": {"vlan": 20, "name": "Other"}},
                    }}}}}}
                self.assertEqual(baseline_field_options(bundle, PERSONA, "3", [MODULE]), [])

    def test_collection_group_does_not_traverse_ambiguous_intermediate_site(self):
        bundle = snapshot()
        scopes(bundle)[1]["metadata"] = {"id": 20, "collectionId": 60}
        scopes(bundle)[2]["metadata"]["siteId"] = 20
        scopes(bundle)[3]["metadata"]["siteId"] = 20
        scopes(bundle).extend([
            {"id": 2, "kind": "site", "name": "Other site record", "metadata": {"id": 21}},
            {"id": "6", "kind": "collection", "metadata": {"id": 60}},
        ])
        result = reference_compliance(bundle, PERSONA, MODULE, "3", "6")
        self.assertEqual(result["target_count"], 0)
        self.assertEqual(result["unknown_membership"], 2)

    def test_numeric_only_grouped_device_remains_visible_but_unqualified(self):
        bundle = snapshot()
        scopes(bundle).append({"id": 8, "kind": "device", "name": "Partial device",
                               "metadata": {"serial": "MOCK-PARTIAL", "siteId": "2"}})
        result = reference_compliance(bundle, PERSONA, MODULE, "3", "2")
        self.assertEqual(result["target_count"], 1)
        self.assertEqual(result["unknown_membership"], 2)
        row = next(f for f in result["findings"] if f["scope"] == "8")
        self.assertEqual(row["status"], "membership_unverified")

    def test_invalid_unrelated_body_does_not_hide_a_vetted_positive_difference(self):
        for collides in (False, True):
            with self.subTest(collides=collides):
                bundle = snapshot("Changed")
                rows(bundle)[2]["effective_view"]["profiles"]["30"] = {
                    "vlan": 20 if collides else 31, "name": "Conflicting saved key"}
                for rules in (None, [RULE]):
                    result = target(bundle, rules=rules)
                    self.assertTrue(result["has_gaps"])
                    self.assertEqual(result["status"], "verification_required" if collides else "differences_observed")
                    self.assertEqual(any(r["status"] == "changed" and r["identity"] == "20"
                                         for r in result["differences"]), not collides)

    def test_conflicting_switch_scope_metadata_is_not_a_qualified_selector(self):
        bundle = snapshot()
        scopes(bundle)[3]["metadata"]["scopeId"] = 400
        with self.assertRaises(ValueError):
            target(bundle)
        bundle = snapshot()
        scopes(bundle)[2]["metadata"]["scopeId"] = 300
        self.assertEqual(baseline_field_options(bundle, PERSONA, "3", [MODULE]), [])

    def test_explicit_foreign_device_function_cannot_be_a_standard_selector(self):
        for aliases in ({"deviceFunction": "CAMPUS_AP"},
                        {"deviceFunction": PERSONA, "persona": "CAMPUS_AP"}):
            with self.subTest(aliases=aliases):
                bundle = snapshot()
                scopes(bundle)[3]["metadata"].update(aliases)
                with self.assertRaises(ValueError):
                    target(bundle)
                group = reference_compliance(bundle, PERSONA, MODULE, "3", "2")
                self.assertEqual(group["target_count"], 0)
                self.assertEqual(group["unknown_membership"], 2)
                bundle = snapshot()
                scopes(bundle)[2]["metadata"].update(aliases)
                self.assertEqual(baseline_field_options(bundle, PERSONA, "3", [MODULE]), [])

    def test_foreign_profile_and_conflicting_exact_vlan_detail_are_not_matches(self):
        for case in ("foreign-function", "individual-contradiction", "exact-detail-fills-field"):
            with self.subTest(case=case):
                bundle = snapshot()
                for row in rows(bundle):
                    row["effective_view"]["profiles"]["20"]["enable"] = True
                current = rows(bundle)[2]["effective_view"]["profiles"]["20"]
                if case == "foreign-function":
                    current["@"] = {"aruba-annotation:device_function": "CAMPUS_AP"}
                else:
                    if case == "exact-detail-fills-field":
                        current.pop("enable")
                    raw = {"vlan": 20, "enable": False}
                    bundle["vlan_instance_details"] = {PERSONA: {"4": {"20": {
                        "effective": {"status": "observed", "profile": raw, "raw": raw},
                    }}}}
                rule = {**RULE, "path": ["enable"], "value": True}
                result = target(bundle, rules=[rule])
                self.assertEqual(result["status"], "differences_observed" if case == "exact-detail-fills-field"
                                 else "verification_required")
                self.assertEqual(result["has_gaps"], case != "exact-detail-fills-field")

    def test_verified_matches_and_positive_field_differences_still_work(self):
        bundle = snapshot()
        self.assertIn(RULE, baseline_field_options(bundle, PERSONA, "3", [MODULE]))
        self.assertEqual(target(bundle, rules=[RULE])["status"], "matches_reference")
        changed = target(snapshot("Changed"), rules=[RULE])
        self.assertEqual(changed["status"], "differences_observed")
        self.assertFalse(changed["has_gaps"])
        self.assertEqual(changed["differences"][0]["rule_path"], ["name"])
