"""Operations acceptance with private, synthetic capture pairs."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from aruba_central.config_app import Workspace
from aruba_central.operations_review import reconcile_inventory, reconciliation_csv, replacement_review, site_readiness
from aruba_central.operations_inbox import change_window
from aruba_central.operations_ticket import TICKET_FIELDS
from aruba_central.operations_view import RECONCILIATION, device_key
from aruba_central.review_dispositions import finding_key, snapshot_binding
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import audit_browser


PERSONA = "ACCESS_SWITCH"
BASELINE = "config-audit-private-baseline.json"
LATER = "config-audit-private-later.json"


def snapshots():
    before = fixture()
    before.update(region="sample", captured_at="2026-03-15T10:00:00+00:00")
    entry = before["results"][PERSONA]
    for scope in entry["scopes"]:
        if scope["id"] == "2":
            scope.update(name="Private Reference", metadata={"id": 20})
        if scope["kind"] == "device":
            scope["metadata"] = {"scopeId": scope["id"], "serial": "S" + scope["id"],
                                 "deviceName": scope["name"], "siteId": 20,
                                 "model": "CX-Example"}
    entry["scopes"].append({"id": "12", "kind": "site", "name": "Private Target", "metadata": {"id": 120}})
    before["inventory"] = [{"inventory": deepcopy(scope["metadata"])} for scope in entry["scopes"] if scope["kind"] == "device"]
    module = entry["modules"]["layer2-vlan"]
    for row in module["scope_results"]:
        for side in ("local_view", "effective_view"):
            if row[side]["status"] == "list_parsed":
                row[side]["count_confirmed"] = True
    site = deepcopy(next(row for row in module["scope_results"] if row["scope"] == "2"))
    site["scope"] = "12"
    module["scope_results"].append(site)
    after = deepcopy(before)
    after["captured_at"] = "2026-03-15T10:20:00+00:00"
    scope = next(scope for scope in after["results"][PERSONA]["scopes"] if scope["id"] == "3")
    scope["name"] = "Replacement switch"
    for metadata in (scope["metadata"], after["inventory"][0]["inventory"]):
        metadata.update(serial="REPLACEMENT-3", deviceName="Replacement switch")
    for row in after["results"][PERSONA]["modules"]["layer2-vlan"]["scope_results"]:
        if row["scope"] in ("3", "12"):
            row["effective_view"]["profiles"]["10"]["name"] = "Changed VLAN"
    return before, after


class OperationsTests(unittest.TestCase):
    def test_private_exports_require_local_session_current_preview_and_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / BASELINE
            path.write_text(json.dumps(snapshots()[0]), encoding="utf-8")
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(BASELINE)
            binding = snapshot_binding(workspace, BASELINE, bundle)
            common = dict(csrf=workspace.csrf, snapshot=BASELINE, binding=binding)
            inventory = dict(**common, mode="reconcile", action="export", asset_csv="serial\nS3\n")
            with served(workspace) as root:
                def post(form, origin=None):
                    request = Request(root + "operations", data=urlencode(form, doseq=True).encode(),
                                      headers={"Origin": origin or f"http://{urlsplit(root).netloc}"})
                    try:
                        response = urlopen(request, timeout=5)
                    except HTTPError as error:
                        response = error
                    with response:
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        return response.status, response.headers.get("Content-Disposition"), response.read()

                self.assertEqual(post(inventory, "https://different.example")[:2], (403, None))
                self.assertEqual(post({**inventory, "csrf": "invalid"})[:2], (403, None))
                self.assertEqual(post({**inventory, "action": ["compare", "export"]})[:2], (400, None))
                self.assertIsNone(post({**inventory, "asset_csv": "serial\n" + "X" * 131072})[1])
                row = workspace.optimization_worklist(bundle)[0]
                ticket = dict(**common, mode="ticket", action="download-redacted", q="", preview="stale",
                              findings=[finding_key(binding, row)],
                              **{key: default for key, (_, default, _) in TICKET_FIELDS.items()})
                status, attachment, body = post(ticket)
                self.assertEqual((status, attachment), (200, None))
                self.assertIn(b"Preview the updated version before downloading", body)
                with path.open("a", encoding="utf-8") as file:
                    file.write(" ")
                self.assertEqual(post(inventory)[:2], (400, None))

    def test_inventory_uses_the_asset_site_and_rejects_competing_serial_columns(self):
        before, _ = snapshots()
        with self.assertRaisesRegex(ValueError, "unique serial"):
            reconcile_inventory(before, "serial,Serial_Number\nS3,S4")
        # A device outside the selected functions can still have a documented siteName.
        raw = before["inventory"][0]["inventory"]
        raw.update(serialNumber=raw.pop("serial"), scopeId="888", siteName="Documented site")
        raw.pop("siteId")
        row = reconcile_inventory(before, "serial_number,site\nS3,Documented site")[-1]
        self.assertEqual(row["state"], "match")
        raw.update(scopeId="3", siteId=20)
        row = reconcile_inventory(before, "serial,site\nS3,Private Reference")[0]
        self.assertEqual(row["fields"], [("site", "unavailable")])
        # A reused device scope alone must never transfer another device's site.
        raw.pop("siteName")
        raw.pop("siteId")
        raw["serialNumber"] = "NEW"
        row = reconcile_inventory(before, "serial,site\nNEW,Private Reference")[0]
        self.assertEqual(row["fields"], [("site", "unavailable")])

    def test_mixed_capture_never_reports_a_verified_match_in_drilldowns(self):
        before, after = snapshots()
        before["collection_checkpoint"] = {"mixed_capture_times": True}
        site = site_readiness(before, PERSONA, "2", ["12"], "vlans")["rows"][0]
        self.assertEqual(site["state"], "unresolved")
        self.assertEqual(site["modules"]["layer2-vlan"]["state"], "unresolved")
        checks = replacement_review(before, after, PERSONA, "3", "3")["rows"][0]["checks"]
        self.assertEqual(checks["local"]["state"], "unresolved")
        self.assertEqual(checks["effective"]["state"], "different")
        self.assertTrue(checks["effective"]["gaps"])

    def test_rollout_requires_site_reads_with_consistent_profile_identities(self):
        before, _ = snapshots()
        target = before["results"][PERSONA]["modules"]["layer2-vlan"]["scope_results"][-1]
        target["scope_kind"] = "device"
        self.assertEqual(site_readiness(before, PERSONA, "2", ["12"], "vlans")["rows"][0]["state"],
                         "unresolved")
        target["scope_kind"] = "site"
        target["effective_view"]["profiles"]["10"]["vlan"] = 20
        self.assertEqual(site_readiness(before, PERSONA, "2", ["12"], "vlans")["rows"][0]["state"],
                         "unresolved")

    def test_replacement_requires_a_unique_inventory_scope_and_serial(self):
        before, after = snapshots()
        after["inventory"].append({"inventory": {"scopeID": "3", "serialNumber": "OTHER"}})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            replacement_review(before, after, PERSONA, "3", "3")

    def test_inventory_preserves_ambiguity_and_escapes_spreadsheet_formulas(self):
        before, _ = snapshots()
        data = "serial,name,site,model\ns3,,Private Reference,CX-Example\nS4,Wrong name,,\ns4,Duplicate,,\nS9,=1+1,,\n,Missing serial,,\n"
        rows = reconcile_inventory(before, data)
        self.assertEqual({row["state"] for row in rows},
                         {"match", "duplicate_serial", "asset_only", "captured_only", "asset_serial_unknown"})
        self.assertIn('"\'=1+1"', reconciliation_csv(rows, RECONCILIATION))
        before["inventory"][0]["inventory"].pop("siteId")
        before["results"][PERSONA]["scopes"][2]["metadata"].pop("siteId")
        row = reconcile_inventory(before, "serial,site\nS3,Private Reference")[0]
        self.assertEqual(row["fields"], [("site", "unavailable")])
        with self.assertRaises(ValueError):
            reconcile_inventory(before, 'serial,name\nS3,"unclosed')

    def test_rollout_checks_only_counted_reads_and_replacement_checks_exact_serial(self):
        before, after = snapshots()
        result = site_readiness(before, PERSONA, "2", ["12"], "vlans")
        self.assertEqual(result["rows"][0]["state"], "match")
        self.assertEqual(site_readiness(before, PERSONA, "2", ["12"], "switching")["rows"][0]["state"], "unresolved")
        report = replacement_review(before, after, PERSONA, "3", "3")
        self.assertEqual(report["rows"][0]["checks"]["effective"]["state"], "different")
        self.assertEqual(report["rows"][0]["checks"]["local"]["state"], "match")
        self.assertTrue(any(row["checks"]["effective"]["state"] == "unresolved" for row in report["rows"]))
        after["inventory"][0]["inventory"]["scopeId"] = "90"
        with self.assertRaises(ValueError):
            replacement_review(before, after, PERSONA, "3", "3")

    def test_change_window_uses_capture_interval_and_reports_partial_overlap(self):
        interval = ("2026-03-15T10:00:00+00:00", "2026-03-15T10:20:00+00:00", False)
        self.assertIn("within the window", change_window(interval, "2026-03-15T09:00", "2026-03-15T11:00"))
        self.assertIn("overlaps", change_window(interval, "2026-03-15T10:05", "2026-03-15T11:00"))
        self.assertIn("outside", change_window(interval, "2026-03-15T11:00", "2026-03-15T12:00"))
        self.assertIn("unavailable", change_window((*interval[:2], True), "2026-03-15T09:00", "2026-03-15T11:00"))
        with self.assertRaises(ValueError):
            change_window(interval, "", "2026-03-15T11:00")


@unittest.skipUnless(sync_playwright, "Browser dependency unavailable")
class OperationsBrowserTests(unittest.TestCase):
    def test_all_operations_from_private_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, capture in zip((BASELINE, LATER), snapshots()):
                (Path(directory) / name).write_text(json.dumps(capture), encoding="utf-8")
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":390,"height":844}, accept_downloads=True)
                    tab.set_default_timeout(7000)
                    errors = []
                    tab.on("pageerror", lambda error: errors.append(str(error)))

                    def open_mode(mode, snapshot=BASELINE):
                        query = urlencode({"snapshot": snapshot, "mode": mode})
                        self.assertEqual(tab.goto(address + "operations?" + query).status, 200)

                    def no_overflow():
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 390)

                    open_mode("")
                    for title in ("Replace a switch", "Reconcile inventory", "Site rollout readiness",
                                  "Drift inbox", "Change ticket builder"):
                        self.assertTrue(tab.get_by_role("navigation", name="Operations tools").get_by_role("link", name=title).is_visible())
                    open_mode("replace")
                    tab.get_by_label("Switch to replace").select_option(device_key(PERSONA, "3"))
                    tab.get_by_role("button", name="Build checklist").click()
                    self.assertTrue(tab.get_by_role("heading", name="Cutover checklist for Switch A").is_visible())
                    tab.get_by_label("Verification snapshot").select_option(LATER)
                    tab.get_by_label("Same workspace tenant").check()
                    tab.get_by_role("button", name="Load replacement switches").click()
                    tab.get_by_label("Replacement switch").select_option("3")
                    tab.get_by_role("button", name="Verify captured settings").click()
                    self.assertTrue(tab.get_by_role("heading", name="Captured replacement checks").is_visible())
                    self.assertTrue(tab.get_by_text("Differences observed", exact=True).first.is_visible())
                    no_overflow()

                    open_mode("reconcile")
                    csv_input = tab.get_by_label("Or paste the CSV")
                    csv_input.fill("serial\nSTALE")
                    tab.get_by_label("Open a CSV file").set_input_files({
                        "name": "invalid.csv", "mimeType": "text/csv", "buffer": b"serial\n\xff",
                    })
                    tab.get_by_role("status").filter(has_text="Could not read").wait_for()
                    self.assertEqual(csv_input.input_value(), "")
                    tab.get_by_label("Open a CSV file").set_input_files({
                        "name": "assets.csv", "mimeType": "text/csv",
                        "buffer": b"serial,name,site\nS3,Switch A,Private Reference\nS9,=1+1,\n",
                    })
                    tab.get_by_role("status").filter(has_text="CSV loaded").wait_for()
                    tab.get_by_role("button", name="Reconcile inventory", exact=True).click()
                    self.assertTrue(tab.get_by_text("Only in asset CSV", exact=True).last.is_visible())
                    tab.get_by_role("combobox", name="Result", exact=True).select_option("asset_only")
                    tab.get_by_role("button", name="Filter results").click()
                    tab.get_by_text("Showing 1–1 of 1", exact=True).wait_for()
                    with tab.expect_download() as downloaded:
                        tab.get_by_role("button", name="Export filtered CSV").click()
                    self.assertEqual(downloaded.value.suggested_filename, "private-inventory-reconciliation.csv")
                    report = Path(downloaded.value.path()).read_text(encoding="utf-8-sig")
                    self.assertIn("S9", report)
                    self.assertNotIn("Switch A", report)
                    self.assertIn("'=1+1", report)
                    no_overflow()

                    # Browsers serialize LF as CRLF. A full-size LF file
                    # must still fit after upload and on subsequent pages.
                    open_mode("reconcile")
                    data = "serial,name\n" + "".join(f"T{i:04d}," + "x" * 19 + "\n" for i in range(5000))
                    data = data[:-1] + "y" * (128 * 1024 - len(data)) + "\n"
                    tab.get_by_label("Open a CSV file").set_input_files({
                        "name": "full.csv", "mimeType": "text/csv", "buffer": data.encode(),
                    })
                    tab.get_by_role("status").filter(has_text="CSV loaded").wait_for()
                    tab.get_by_role("button", name="Reconcile inventory", exact=True).click()
                    tab.locator("#reconciliation-results").get_by_role("button", name="Next").click()
                    self.assertTrue(tab.get_by_text("Showing 51–100 of 5003").is_visible())

                    open_mode("rollout")
                    tab.get_by_label("Reference site").select_option("2")
                    tab.get_by_label("Requirements").select_option("vlans")
                    tab.get_by_role("checkbox", name="Private Target").check()
                    tab.get_by_role("button", name="Assess rollout readiness").click()
                    self.assertTrue(tab.get_by_text("Count-confirmed match", exact=True).is_visible())
                    tab.get_by_role("button", name="Review checks").click()
                    tab.get_by_role("dialog").get_by_role("heading", name="Private Target").wait_for()
                    tab.get_by_role("button", name="Close inspector").click()
                    no_overflow()

                    open_mode("inbox", LATER)
                    tab.get_by_label("Previous snapshot").select_option(BASELINE)
                    tab.get_by_label("Same workspace tenant").check()
                    tab.get_by_text("Change window (UTC)", exact=True).click()
                    tab.get_by_label("Window starts (UTC)").fill("2026-03-15T09:50")
                    tab.get_by_label("Window ends (UTC)").fill("2026-03-15T10:30")
                    tab.get_by_role("button", name="Review changes").click()
                    self.assertTrue(tab.get_by_text("Both captures fall within the window", exact=False).is_visible())
                    tab.locator("#inbox-results").get_by_role("link", name="Review", exact=True).first.click()
                    tab.get_by_label("Decision").select_option("intentional")
                    tab.get_by_label("Review note").fill("Review fixture")
                    tab.get_by_role("button", name="Save review decision").click()
                    tab.get_by_role("status").filter(has_text="Review decision saved.").wait_for()
                    tab.get_by_label("Review status").select_option("intentional")
                    tab.get_by_role("button", name="Review changes").click()
                    tab.locator("#inbox-results").get_by_role("link", name="Review", exact=True).first.click()
                    self.assertEqual(tab.get_by_label("Review note").input_value(), "Review fixture")
                    no_overflow()

                    search = urlencode({"snapshot": BASELINE, "mode": "ticket", "q": "layer2-vlan"})
                    self.assertEqual(tab.goto(address + "operations?" + search).status, 200)
                    tab.locator("[data-ticket-finding]").first.check()
                    tab.get_by_label("Ticket title").fill("Private custom draft")
                    tab.get_by_label("Search all assessment findings").fill("no-such-finding")
                    tab.get_by_role("button", name="Find findings").click()
                    tab.get_by_text("No matching assessment findings.", exact=False).wait_for()
                    self.assertEqual(tab.locator("[data-ticket-finding]:checked").count(), 1)
                    self.assertEqual(tab.get_by_label("Ticket title").input_value(), "Private custom draft")
                    self.assertNotIn("Private", tab.url)

                    self.assertEqual(tab.goto(address + "assessment?" + urlencode({"snapshot": BASELINE})).status, 200)
                    tab.locator("#bulk-review-table [data-bulk-key]").first.check()
                    tab.get_by_role("button", name="Build change ticket").click()
                    self.assertEqual(tab.locator("[data-ticket-finding]:checked").count(), 1)
                    tab.get_by_label("Ticket title").fill("Private maintenance reference")
                    tab.get_by_role("button", name="Preview change ticket").click()
                    self.assertTrue(tab.get_by_role("heading", name="Redacted sharing preview").is_visible())
                    tab.get_by_label("Ticket title").fill("Changed after preview")
                    tab.get_by_role("button", name="Download redacted draft").click()
                    tab.get_by_role("status").filter(has_text="Preview the current ticket again").wait_for()
                    tab.get_by_label("Ticket title").fill("Private maintenance reference")
                    with tab.expect_download() as redacted:
                        tab.get_by_role("button", name="Download redacted draft").click()
                    self.assertEqual(redacted.value.suggested_filename, "redacted-change-ticket.txt")
                    sharing = Path(redacted.value.path()).read_text()
                    self.assertNotIn("Private maintenance reference", sharing)
                    self.assertNotIn(BASELINE, sharing)
                    self.assertIn("Post-change validation", sharing)
                    tab.get_by_text("Private ticket preview", exact=True).click()
                    with tab.expect_download() as private:
                        tab.get_by_role("button", name="Download private draft").click()
                    self.assertEqual(private.value.suggested_filename, "private-change-ticket.txt")
                    self.assertIn("Private maintenance reference", Path(private.value.path()).read_text())
                    self.assertNotIn(address.rsplit("/", 2)[1], sharing)
                    no_overflow()
                    self.assertEqual(errors, [])
                finally:
                    browser.close()
