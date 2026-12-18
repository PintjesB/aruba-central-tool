"""Consolidation private exports use bounded exact evidence requests."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import snapshot_binding
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import audit_browser


def capture_with_findings(directory):
    bundle = fixture()
    profiles = {str(i): {"vlan": i, "name": f"Batch review VLAN {i}"} for i in range(2000, 2035)}
    vlan = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]
    for row in vlan["scope_results"]:
        if row["scope"] in ("3", "4"):
            for side in ("local_view", "effective_view"):
                row[side]["profiles"].update(profiles)
    bundle["library"]["modules"]["layer2-vlan"]["profiles"].update(profiles)
    path = Path(directory) / "config-audit-export-batch.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    return path


class AdvisorExportBatchTests(unittest.TestCase):
    def test_batch_is_exact_ordered_bounded_and_all_or_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = capture_with_findings(directory)
            original = capture.read_bytes()
            other = capture.with_name("config-audit-other.json")
            other.write_bytes(original)
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(capture.name)
            binding = snapshot_binding(workspace, capture.name, bundle)
            findings = workspace.consolidation_snapshot(bundle)
            ids = [f["id"] for f in findings if f["preview_selectable"]]
            blocked = next(f["id"] for f in findings if not f["preview_selectable"])
            first, second = ids[:2]
            selectors = {"snapshot": capture.name, "binding": binding}

            with served(workspace) as root:
                def get(**query):
                    with urlopen(root + "advisor-plan?" + urlencode({**selectors, **query}), timeout=5) as response:
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        return json.load(response)

                left, right = get(group=first), get(group=second)
                self.assertEqual(get(groups=f"{second},{first}"), [right, left])
                self.assertEqual(get(groups=first), [left])
                self.assertEqual([f["id"] for f in get(groups=",".join(ids[:16]))], ids[:16])
                for query in (
                    {"groups": ",".join(ids[:17])}, {"groups": f"{first},{first}"},
                    {"groups": f"{first},{'0' * 24}"}, {"groups": f"{first},{blocked}"},
                    {"groups": f"{first},"}, {"groups": first, "group": second},
                    {"groups": first, "snapshot": other.name},
                ):
                    with self.subTest(query=query), self.assertRaises(HTTPError) as failure:
                        get(**query)
                    self.assertEqual(failure.exception.code, 400)
                with tempfile.TemporaryDirectory() as foreign_dir:
                    foreign = Path(foreign_dir) / capture.name
                    foreign.write_bytes(original)
                    with served(Workspace(foreign_dir)) as foreign_root:
                        private = urlencode({**selectors, "groups": f"{first},{second}"})
                        with self.assertRaises(HTTPError) as failure:
                            urlopen(foreign_root + "advisor-plan?" + private, timeout=5)
                        self.assertEqual(failure.exception.code, 400)
                        self.assertNotIn(first.encode(), failure.exception.read())
                self.assertEqual(capture.read_bytes(), original)
                capture.write_bytes(original + b" ")
                for query in ({"group": first}, {"groups": f"{first},{second}"}):
                    with self.subTest(stale=query), self.assertRaises(HTTPError) as failure:
                        get(**query)
                    self.assertEqual(failure.exception.code, 400)


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class AdvisorExportBatchBrowserTests(unittest.TestCase):
    def test_35_selected_export_exact_evidence_across_batches(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = capture_with_findings(directory)
            original = capture.read_bytes()
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width in (390, 1440):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 900},
                                                   accept_downloads=True, service_workers="block")
                            tab.set_default_timeout(10000)
                            requests, denied, downloads = [], [], []
                            def only_workspace(route):
                                req = route.request
                                if req.method != "GET" or not req.url.startswith(root):
                                    denied.append(req.method)
                                    route.abort()
                                    return
                                url = urlsplit(req.url)
                                if url.path.endswith("/advisor-plan"):
                                    requests.append(parse_qs(url.query))
                                route.continue_()
                            tab.route("**/*", only_workspace)
                            tab.on("download", lambda item: downloads.append(item.suggested_filename))
                            query = urlencode({"snapshot": capture.name, "finding": "reuse_library"})
                            self.assertEqual(tab.goto(root + "advisor?" + query).status, 200)
                            tab.locator("#search").fill("Batch review VLAN")
                            tab.locator("#select-visible").click()
                            checked = tab.locator("#advisor-table .choose:checked")
                            expected = checked.evaluate_all("items=>items.map(el=>JSON.parse(el.dataset.plan).id)")
                            self.assertEqual(len(expected), 35)
                            tab.locator("#open-preview").click()
                            export = tab.locator("#export-plan")
                            with tab.expect_download() as downloaded:
                                export.click()
                            report = json.loads(Path(downloaded.value.path()).read_bytes())
                            self.assertEqual([item["id"] for item in report["recommendations"]], expected)
                            self.assertEqual([item["id"] for item in report["selection_manifest"]["selections"]], expected)
                            self.assertEqual(report["snapshot"], capture.name)
                            self.assertFalse(report["safe_to_apply"])
                            self.assertTrue(all("dependency_review" in item and item["preview_selectable"]
                                                for item in report["recommendations"]))
                            self.assertEqual([len(req.get("groups", req.get("group"))[0].split(","))
                                              for req in requests], [16, 16, 3])
                            self.assertTrue(all(req["snapshot"] == [capture.name]
                                                and req["binding"] == [report["selection_manifest"]["snapshot_binding"]]
                                                for req in requests))
                            self.assertEqual(denied, [])
                            self.assertEqual(downloads, ["consolidation-preview.json"])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)

    def test_snapshot_replaced_after_first_batch_does_not_download(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = capture_with_findings(directory)
            replacement = capture.read_bytes() + b"\n"
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844},
                                           accept_downloads=True, service_workers="block")
                    tab.set_default_timeout(10000)
                    statuses, downloads, denied = [], [], []
                    def replace_after_first_evidence(route):
                        req = route.request
                        if req.method != "GET" or not req.url.startswith(root):
                            denied.append(req.method)
                            route.abort()
                        elif urlsplit(req.url).path.endswith("/advisor-plan"):
                            response = route.fetch(max_redirects=0)
                            statuses.append(response.status)
                            if len(statuses) == 1:
                                capture.write_bytes(replacement)
                            route.fulfill(response=response)
                        else:
                            route.continue_()
                    tab.route("**/*", replace_after_first_evidence)
                    tab.on("download", lambda item: downloads.append(item.suggested_filename))
                    query = urlencode({"snapshot": capture.name, "finding": "reuse_library"})
                    tab.goto(root + "advisor?" + query)
                    tab.locator("#search").fill("Batch review VLAN")
                    tab.locator("#select-visible").click()
                    tab.locator("#open-preview").click()
                    tab.locator("#export-plan").click()
                    tab.locator("#preview").get_by_role("alert").wait_for()
                    self.assertIn("evidence is unavailable or changed", tab.locator("#preview").get_by_role("alert").inner_text())
                    self.assertEqual(statuses, [200, 400])
                    self.assertEqual(downloads, [])
                    self.assertEqual(denied, [])
                    self.assertEqual(tab.locator("#advisor-table .choose:checked").count(), 35)
                    self.assertEqual(capture.read_bytes(), replacement)
                finally:
                    browser.close()
