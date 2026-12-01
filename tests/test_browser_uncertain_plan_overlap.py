import unittest
import shutil
from pathlib import Path
from unittest.mock import patch

class BrowserUncertainPlanOverlapTests(unittest.TestCase):
    def test_browser_calculation_matches_private_review_category(self):
        # The browser tests use Playwright in CI; exercise the actual embedded
        # calculation without loading private snapshots or external resources.
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Browser test dependency unavailable")
        from aruba_central import workspace_views
        source=Path(workspace_views.__file__).read_text(encoding="utf-8")
        start=source.index("function bulkReview(chosen){")
        end=source.index("function selection(){",start)
        script=source[start:end].replace("__ATOMIC_MODULES__",'["dns"]')
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                                      args=["--no-sandbox"])
            try:
                page=browser.new_page()
                page.evaluate("() => { window.dependencyOrder=chosen=>({order:chosen.map(f=>f.id),blocked:[],relationships:[]}); }")
                page.evaluate("() => {" + script + ";window.bulkReview=bulkReview;}")
                common={"module":"roles","identity":"r","persona":"ACCESS_SWITCH","action":"reuse_library","sources":[]}
                first={**common,"id":"a","recipient_evidence":{"known":[],"unknown":[{"scope":"1"}]}}
                second={**common,"id":"b","recipient_evidence":{"known":[{"scope":"1"}],"unknown":[]}}
                result=page.evaluate("chosen=>window.bulkReview(chosen)",[first,second])
                self.assertEqual(result["possible_recipient_overlap_pairs"],[["a","b"]])
                self.assertEqual(result["collisions"],[])
                first["recipient_evidence"]["known"]=[{"scope":"1"}]
                result=page.evaluate("chosen=>window.bulkReview(chosen)",[first,second])
                self.assertEqual(result["possible_recipient_overlap_pairs"],[])
                self.assertTrue(result["collisions"])
            finally:
                browser.close()
