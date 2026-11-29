"""Specialized workbenches retain their parent route and display precise context."""
import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from aruba_central.workspace_ui import page, navigation
from test_consolidation import fixture


class WorkbenchContextTests(unittest.TestCase):
    def test_static_context_keeps_parent_navigation_and_private_page_title(self):
        nav=navigation("/local/","config-audit-example.json")
        html=page("Scopes","<section>Private device name</section>",nav,context_title="Device review")
        self.assertIn("<title>Device review · Central Workspace</title>",html)
        self.assertIn('data-nav="Inventory" aria-current="page"',html)
        self.assertEqual(html.count('aria-current="page"'),1)
        self.assertIn('id="workspace-parent">Inventory</span>',html)
        self.assertNotIn("<title>Private device name",html)

    def test_specialized_routes_keep_parent_section(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            for mode,title in (("routing","Routing configuration"),("wireless","Wireless access"),
                               ("membership","Scope membership"),("security","Switch security"),("groups","Device groups")):
                with self.subTest(mode=mode):
                    html=w.scopes({"snapshot":name,"mode":mode})
                    self.assertIn("<title>"+title+" · Central Workspace</title>",html)
                    self.assertIn('data-nav="Inventory" aria-current="page"',html)
                    self.assertEqual(html.count('aria-current="page"'),1)
            html=w.comparison({"snapshot":name,"mode":"matrix"})
            self.assertIn("<title>Multi-scope comparison · Central Workspace</title>",html)
            self.assertIn('data-nav="Compare" aria-current="page"',html)
            html=w.assignments({"snapshot":name,"mode":"batch"})
            self.assertIn("<title>Multi-profile placement · Central Workspace</title>",html)
            self.assertIn('data-nav="Library assignments" aria-current="page"',html)
