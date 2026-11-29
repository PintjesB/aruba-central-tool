import unittest
from aruba_central.workspace_views import scope_filter_form
from test_consolidation import fixture


class CompactScopeFilterTests(unittest.TestCase):
    def test_fixed_mode_is_not_an_editable_selector_and_reset_stays_in_workbench(self):
        html = scope_filter_form("/local/","scopes","config-audit-example.json",fixture(),
            "ACCESS_SWITCH",(),extra_fields=(("mode","Workspace","routing",[("routing","Routing configuration")]),))
        self.assertIn('<input type="hidden" name="mode" value="routing">',html)
        self.assertNotIn('<select name="mode"',html)
        self.assertIn('snapshot=config-audit-example.json&amp;mode=routing',html)

    def test_real_mode_choices_remain_editable(self):
        html = scope_filter_form("/local/","scopes","config-audit-example.json",fixture(),
            "ACCESS_SWITCH",(),extra_fields=(("mode","Workspace","routing",[("routing","Routing"),("wireless","Wireless")]),))
        self.assertIn('<select',html)
        self.assertIn('name="mode"',html)
        self.assertNotIn('<input type="hidden" name="mode"',html)
