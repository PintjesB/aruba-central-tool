import csv
import io
import shutil
import unittest

from aruba_central.workspace_ui import page, table, tr, e

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


class FilteredCsvTests(unittest.TestCase):
    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_export_all_filtered_rows_and_escape_spreadsheet_formulas(self):
        rows = [tr("Office", e('=HYPERLINK("https://example.invalid")'), "Inspect")
                for _ in range(35)] + [tr("Lab", "excluded", "Inspect")]
        html = page("Export", table(("Site", "Value", ""), rows, search=True))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
            try:
                tab = browser.new_page(accept_downloads=True)
                tab.set_content(html)
                tab.locator("[data-table-search]").fill("Office")
                self.assertEqual(tab.locator("tbody > tr:visible").count(), 30)
                with tab.expect_download() as download:
                    tab.locator("[data-export-csv]").click()
                data = download.value.path().read_text(encoding="utf-8-sig")
                records = list(csv.reader(io.StringIO(data)))
                self.assertEqual(records[0], ["Site", "Value"])
                self.assertEqual(len(records), 36)
                self.assertTrue(all(row[0] == "Office" and row[1].startswith("'=") for row in records[1:]))
                tab.locator("[data-table-search]").fill("no match")
                self.assertTrue(tab.locator("[data-export-csv]").is_disabled())
            finally:
                browser.close()

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_search_and_csv_exclude_inert_markup_but_keep_hidden_data(self):
        literal = "Literal <noscript> configuration value"
        fallback = '<noscript><a href="/review?snapshot=fallback-url-marker">Review</a></noscript>'
        rows = [tr("Office", e(literal) + fallback, "Hidden field marker", "Inspect"),
                tr("Lab", "Other setting" + fallback, "Other field", "Inspect")]
        html = page("Export", table(("Site", "Value", "Detail", ""), rows, search=True,
                                    default_hidden=("Detail",)))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                args=["--no-sandbox"])
            try:
                tab = browser.new_page(accept_downloads=True)
                tab.set_content(html)
                search = tab.locator("[data-table-search]")
                search.fill("fallback-url-marker")
                self.assertEqual(tab.locator("tbody > tr:visible").count(), 0)
                self.assertTrue(tab.locator("[data-export-csv]").is_disabled())
                search.fill("Hidden field marker")
                self.assertEqual(tab.locator("tbody > tr:visible").count(), 1)
                self.assertTrue(tab.locator("tbody > tr:visible td").nth(2).is_hidden())
                with tab.expect_download() as download:
                    tab.locator("[data-export-csv]").click()
                records = list(csv.reader(io.StringIO(download.value.path().read_text(encoding="utf-8-sig"))))
                self.assertEqual(records, [["Site", "Value", "Detail"],
                                          ["Office", literal, "Hidden field marker"]])
            finally:
                browser.close()
