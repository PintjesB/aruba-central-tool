import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from test_consolidation import fixture


class CustomerAssessmentTests(unittest.TestCase):
    def test_report_contains_aggregate_counts_not_raw_device_names(self):
        bundle = fixture()
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["name"] = "private-device-marker"
        bundle["collection_checkpoint"] = {"mixed_capture_times": True}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            html = workspace.assessment({"snapshot": name, "mode": "customer-report"})
            self.assertIn("Network configuration assessment", html)
            self.assertIn("Evidence gaps and validation", html)
            self.assertIn("Reference observations requiring investigation", html)
            self.assertIn("Contextual reference observations", html)
            self.assertIn("Profiles with returned field differences", html)
            self.assertIn("Evidence-only variant groups", html)
            self.assertNotIn("Divergent policy variants", html)
            self.assertIn("Print / save PDF", html)
            self.assertIn("Evidence limitation", html)
            self.assertIn("@media print", html)
            self.assertNotIn("private-device-marker", html)
            self.assertIn("Open customer assessment report", workspace.assessment({"snapshot": name}))


    def test_browser_print_layout_hides_workspace_controls(self):
        import shutil
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            html = Workspace(directory).assessment({"snapshot": name, "mode": "customer-report"})
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                try:
                    tab = browser.new_page(viewport={"width": 794, "height": 1123}, color_scheme="dark")
                    tab.set_content(html)
                    tab.evaluate("document.documentElement.dataset.theme = 'dark'")
                    tab.evaluate("document.documentElement.classList.add('mobile-nav')")
                    tab.emulate_media(media="print")
                    for selector in (".sidebar", ".topbar", ".report-actions"):
                        self.assertEqual(tab.locator(selector).evaluate("(el) => getComputedStyle(el).display"), "none")
                    self.assertEqual(tab.evaluate("getComputedStyle(document.documentElement).colorScheme"), "light")
                    self.assertEqual(tab.evaluate("getComputedStyle(document.querySelector('.app-body'), '::before').display"), "none")
                    self.assertTrue(tab.locator("main h1").is_visible())
                    self.assertNotIn("0",tab.locator(".report-finding-count").all_text_contents())
                    self.assertGreater(tab.locator(".report-zero-summary").count(),0)
                    self.assertIn("0 recorded for each",tab.locator(".report-zero-summary").first.inner_text())
                    self.assertEqual(tab.locator(".report-execution").evaluate("el=>getComputedStyle(el).breakInside"),"avoid")
                    self.assertTrue(tab.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                    pdf = tab.pdf(format="A4", prefer_css_page_size=True)
                    self.assertTrue(pdf.startswith(b"%PDF"))
                    self.assertGreater(len(pdf), 1000)
                    # Keep actual synthetic print evidence, not only a PDF signature.
                    import os
                    preview = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
                    if preview:
                        output = Path(preview) / "print-qualification"
                        output.mkdir(parents=True, exist_ok=True)
                        (output / "customer-assessment-a4.pdf").write_bytes(pdf)
                        tab.screenshot(path=str(output / "customer-assessment-print.png"),
                                       full_page=True, animations="disabled")
                finally:
                    browser.close()


    def test_customer_report_visual_sections_and_standalone_export(self):
        from aruba_central.customer_assessment import report_view
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            workspace=Workspace(directory)
            html=report_view(workspace,{"snapshot":name},standalone=True)
            self.assertIn('class="report-kpis"',html)
            self.assertIn('class="report-stack"',html)
            self.assertIn('class="report-opportunities"',html)
            self.assertIn('class="report-findings"',html)
            self.assertIn("not assessed risk severities",html)
            self.assertIn("Detailed module rows are included in Excel",html)
            self.assertNotIn('class="sidebar"',html)
            self.assertNotIn(workspace.token,html)
            self.assertNotIn("Switch A",html)
