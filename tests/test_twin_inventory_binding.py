"""Saved graph site evidence must follow the released inventory contract."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from aruba_central.network_twin import build


class TwinInventoryBindingTests(unittest.TestCase):
    @staticmethod
    def _bundle(sites, hint, *, site_id=2):
        return {"schema": 1, "kind": "configuration_audit", "captured_at": "2026-12-22T00:00:00Z",
                "inventory": [{"inventory": {"serial": "SYNTHETIC-SWITCH", "siteId": site_id,
                                              "siteName": hint, "deviceName": "SYNTHETIC"},
                               "identity": {"persona": "ACCESS_SWITCH"}}],
                "results": {"ACCESS_SWITCH": {"scopes": [
                    {"id": sid, "kind": "site", "name": label, "metadata": {"id": entity}}
                    for sid, entity, label in sites], "modules": {}}}}

    def test_conflicting_capture_mappings_do_not_restore_the_direct_site_hint(self):
        for sites in ([("22", 2, "North"), ("23", 2, "South")],
                      [("22", 2, "Office"), ("23", "002", "South")],
                      [("22", 2, "Office"), ("22", 2, "Office")]):
            with self.subTest(sites=sites):
                bundle = self._bundle(sites, "Office")
                before = deepcopy(bundle)
                with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")):
                    graph = build(bundle)
                node = graph["nodes"]["SYNTHETIC-SWITCH"]
                self.assertEqual(node["site"], "Unassigned")
                self.assertEqual(node["source"], "Central")
                self.assertEqual(graph["links"], [])
                self.assertFalse(graph["safe_to_apply"])
                self.assertEqual(bundle, before)

    def test_direct_or_unambiguous_concordant_sites_keep_their_label(self):
        for sites, hint, want in (([], "Office", "Office"),
                                  ([("22", 2, "Office")], " office ", "Office"),
                                  ([("22", 2, "North")], "Office", "Unassigned"),
                                  ([("22", "002", "North")], None, "North")):
            with self.subTest(sites=sites, hint=hint):
                graph = build(self._bundle(sites, hint))
                self.assertEqual(graph["nodes"]["SYNTHETIC-SWITCH"]["site"], want)
