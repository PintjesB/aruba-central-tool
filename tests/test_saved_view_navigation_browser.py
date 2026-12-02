"""Contextual saved views and task-heading navigation."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode,parse_qs,urlsplit
from aruba_central.config_app import Workspace
from aruba_central.filter_presets import save_preset,read_presets
from aruba_central.review_dispositions import snapshot_binding
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served,sync_playwright


@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class SavedViewNavigationTests(unittest.TestCase):
    def test_apply_save_and_snapshot_binding_without_leaving_task(self):
        name="config-audit-example.json"
        other="config-audit-other.json"
        with tempfile.TemporaryDirectory() as directory:
            for filename in (name,other):
                (Path(directory)/filename).write_text(json.dumps(synthetic_bundle()))
            workspace=Workspace(directory)
            binding=snapshot_binding(workspace,name,workspace.reviewed_snapshot(name))
            save_preset(workspace,name,"overrides",{"module":"layer2-vlan"},"VLAN review",binding)
            save_preset(workspace,name,"overrides",{"device":"3"},"Specific switch",binding)
            with served(workspace) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    base=address+"overrides?"+urlencode({"snapshot":name})
                    self.assertEqual(tab.goto(base).status,200)
                    menu=tab.locator(".saved-view-menu")
                    self.assertFalse(menu.evaluate("el=>el.open"))
                    menu.locator("summary").click()
                    menu.get_by_role("link",name="VLAN review").click()
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["module"],["layer2-vlan"])
                    menu.locator("summary").click()
                    menu.locator('[name="name"]').fill("Another VLAN view")
                    with tab.expect_navigation() as nav:
                        menu.get_by_role("button",name="Save view").click()
                    self.assertEqual(nav.value.status,200)
                    self.assertTrue(urlsplit(tab.url).path.endswith("/overrides"))
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["module"],["layer2-vlan"])
                    self.assertIn("Another VLAN view",[r["name"] for r in read_presets(directory)])
                    menu.locator("summary").click()
                    tab.keyboard.press("Escape")
                    self.assertFalse(menu.evaluate("el=>el.open"))
                    tab.goto(address+"overrides?"+urlencode({"snapshot":other}))
                    menu.locator("summary").click()
                    self.assertEqual(menu.get_by_role("link",name="Specific switch").count(),0)
                    self.assertTrue(menu.get_by_role("link",name="VLAN review").is_visible())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":"membership"}))
                    back=tab.locator(".task-heading .task-back")
                    self.assertTrue(back.is_visible())
                    target=back.get_attribute("href")
                    self.assertEqual(parse_qs(urlsplit(target).query)["snapshot"],[name])
                    self.assertEqual(tab.locator("main > p > a").filter(has_text="Return to").count(),0)
                    back.click()
                    self.assertTrue(urlsplit(tab.url).path.endswith("/scopes"))
                finally:
                    browser.close()
