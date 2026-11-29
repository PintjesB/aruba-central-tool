"""Verify command palette snapshot search with real loopback navigation."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from aruba_central.config_app import Workspace
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class CommandSnapshotSearchTests(unittest.TestCase):
    def test_search_actions_open_exact_selected_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            with served(Workspace(directory)) as address, sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1280,"height":800})
                    tab.set_default_timeout(5000)
                    self.assertEqual(tab.goto(address+"?snapshot="+name).status,200)
                    tab.keyboard.press("Control+k")
                    tab.locator("#command-query").fill("Switch A")
                    searches=tab.locator('#command-results a[data-command-kind="snapshot"]')
                    self.assertEqual(searches.count(),2)
                    self.assertEqual(parse_qs(urlsplit(searches.first.get_attribute("href")).query),
                                     {"snapshot":[name],"mode":["entities"],"q":["Switch A"]})
                    searches.first.click()
                    self.assertEqual(tab.locator('input[name="q"]').input_value(),"Switch A")
                    self.assertTrue(tab.get_by_role("heading",name="Find devices and profiles",exact=True).is_visible())
                    self.assertTrue(tab.get_by_text("Switch A",exact=True).first.is_visible())
                    tab.keyboard.press("Control+k")
                    tab.locator("#command-query").fill("Local repeat")
                    tab.locator('#command-results a[data-command-kind="snapshot"]').last.click()
                    self.assertEqual(tab.locator('input[name="q"]').input_value(),"Local repeat")
                    self.assertTrue(tab.get_by_role("heading",name="Configuration search",exact=True).is_visible())
                    self.assertTrue(tab.get_by_role("heading",name="matching fields",exact=False).is_visible())
                    tab.keyboard.press("Control+k")
                    term = '<b>private</b> & "quoted"'
                    tab.locator("#command-query").fill(term)
                    target=tab.locator('#command-results a[data-command-kind="snapshot"]').first.get_attribute("href")
                    self.assertEqual(parse_qs(urlsplit(target).query)["q"],[term])
                    self.assertEqual(tab.locator("#command-results b").count(),0)
                finally:
                    browser.close()

    def test_no_snapshot_does_not_offer_data_search(self):
        with tempfile.TemporaryDirectory() as directory:
            with served(Workspace(directory)) as address, sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    self.assertEqual(tab.goto(address).status,200)
                    tab.locator("#workspace-command").click()
                    tab.locator("#command-query").fill("not captured")
                    self.assertEqual(tab.locator('#command-results a[data-command-kind="snapshot"]').count(),0)
                    self.assertTrue(tab.locator("#command-empty").is_visible())
                finally:
                    browser.close()
