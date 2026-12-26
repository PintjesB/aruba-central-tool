import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch

from aruba_central.config_app import Workspace, audit_files, compare_devices, handler_for, read_audit


class WorkspaceTests(unittest.TestCase):
    def fixture(self):
        def view(v):
            return {"status": "list_parsed", "profiles": {"10": {"vlan": 10, "name": v}}}
        return {"schema": 1, "kind": "configuration_audit", "results": {
            "ACCESS_SWITCH": {"scopes": [{"id": "a", "kind": "device", "name": "A"},
                                        {"id": "b", "kind": "device", "name": "B"}],
                              "modules": {"layer2-vlan": {"scope_results": [
                                  {"scope": "a", "effective_view": view("A")},
                                  {"scope": "b", "effective_view": view("B")}]},
                                  "ethernet-interfaces": {"scope_results": []}}}}}

    def test_library_and_explorer_history_reject_replacement_not_other_tabs(self):
        from aruba_central import workspace_views as views
        from aruba_central.config_app import snapshot_fingerprint
        from aruba_central.review_dispositions import digest
        from test_toolbox_visual_audit import synthetic_bundle

        with tempfile.TemporaryDirectory() as directory:
            first, other = (Path(directory) / f"config-audit-{label}.json" for label in ("first", "other"))
            data = json.dumps(synthetic_bundle())
            other.write_text(data)
            real_load = views.load
            for view, params in ((views.library_view, {"module": "layer2-vlan"}),
                                 (views.explorer_view, {"persona": "ACCESS_SWITCH", "scope": "3", "module": "layer2-vlan"})):
                for replace in (False, True):
                    with self.subTest(view=view.__name__, replace=replace):
                        first.write_text(data)
                        workspace = Workspace(directory)
                        binding = digest(snapshot_fingerprint(workspace.directory, first.name))
                        query = {"snapshot": first.name, **params}

                        def interrupt(*args, **kwargs):
                            loaded = real_load(*args, **kwargs)
                            if replace:
                                staged = first.with_suffix(".partial")
                                staged.write_text(data)
                                staged.replace(first)
                            else:
                                workspace.reviewed_snapshot(other.name)
                            return loaded

                        with patch.object(views, "load", side_effect=interrupt):
                            if replace:
                                with self.assertRaisesRegex(ValueError, "Snapshot changed"):
                                    view(workspace, query)
                            else:
                                html = view(workspace, query)
                                self.assertIn(f'data-snapshot-binding="{binding}"', html)
                        self.assertEqual(first.read_text(), data)

    def test_comparison_history_binding_follows_file_not_one_entry_cache(self):
        from test_toolbox_visual_audit import synthetic_bundle
        from aruba_central.config_app import snapshot_fingerprint
        from aruba_central.review_dispositions import digest
        from aruba_central.workspace_views import comparison_view

        with tempfile.TemporaryDirectory() as directory:
            first, other = (Path(directory) / f"config-audit-{label}.json" for label in ("first", "other"))
            data = json.dumps(synthetic_bundle())
            first.write_text(data)
            other.write_text(data)
            ws = Workspace(directory)
            query = {"snapshot": first.name, "persona": "ACCESS_SWITCH", "left": "3", "right": "4", "module": "layer2-vlan"}
            binding = digest(snapshot_fingerprint(ws.directory, first.name))

            def switch_tab(*args):
                result = compare_devices(*args)
                ws.reviewed_snapshot(other.name)  # Simulate another tab after A loaded.
                return result

            with patch("aruba_central.config_app.compare_devices", side_effect=switch_tab):
                html = comparison_view(ws, query)
            self.assertEqual(html.count(f'data-snapshot-binding="{binding}"'), 2)
            self.assertEqual(first.read_text(), data)

            def replace_file(*args):
                result = compare_devices(*args)
                staged = first.with_suffix(".partial")
                staged.write_text(data)
                staged.replace(first)
                return result

            with patch("aruba_central.config_app.compare_devices", side_effect=replace_file):
                with self.assertRaisesRegex(ValueError, "Snapshot changed"):
                    comparison_view(ws, query)

    def test_comparison_preserves_unknown_and_excludes_infrastructure_by_default(self):
        data = self.fixture()
        result = compare_devices(data, "ACCESS_SWITCH", "a", "b")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["status"], "different")
        self.assertEqual(result[0]["differences"][0]["identity"], "10")
        self.assertEqual(compare_devices(data, "ACCESS_SWITCH", "a", "b", "ethernet-interfaces")[0]["status"],
                         "unqualified")
        with self.assertRaises(ValueError):
            compare_devices(data, "ACCESS_SWITCH", "a", "a")

    def test_device_comparison_distinguishes_individual_details_and_sampled_evidence(self):
        bundle = self.fixture()
        scopes = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for row in scopes:
            row["effective_view"]["count_confirmed"] = True
        scopes[1]["effective_view"]["profiles"]["10"]["name"] = "A"
        def detail(enabled):
            return {"status": "identity_observed", "profile": {"vlan": 10, "name": "A", "enable": enabled}}
        def scope(evidence):
            return {"layer2-vlan": {"10": {"effective": evidence}}}
        profiles = {"a": scope(detail(True)), "b": scope(detail(False))}
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": profiles}}
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        self.assertEqual(result["status"], "unqualified")
        row = result["differences"][0]
        self.assertEqual(row["status"], "individual_evidence_conflict")
        self.assertEqual(row["presence"]["left_state"], "individual_conflict")
        self.assertEqual(row["individual"]["fields"][0]["path"], ["enable"])
        profiles["b"] = scope({"status": "collection_only_sampled"})
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        self.assertEqual(result["status"], "unqualified")
        self.assertIsNone(result["differences"][0]["individual"]["right"])
        profiles["b"] = scope(detail(True))
        self.assertEqual(compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]["status"], "unqualified")
        # Matching individual bodies alone cannot override contradictions.
        for row in scopes:
            row["effective_view"]["profiles"]["10"]["enable"] = True
        self.assertEqual(compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]["status"], "exact_match")

    def test_device_comparison_qualifies_absence_and_keeps_individual_only_profiles(self):
        bundle = self.fixture()
        rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows[1]["effective_view"]["profiles"] = {}
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        self.assertEqual(result["status"], "unqualified")
        self.assertEqual(result["differences"][0]["status"], "presence_unqualified")
        rows[1]["effective_view"]["count_confirmed"] = True
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        self.assertEqual(result["differences"][0]["status"], "left_only")
        rows[1]["effective_view"]["pagination_status"] = "request_failed"
        self.assertEqual(compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]["status"], "unqualified")
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"b": {"layer2-vlan": {"20": {
            "effective": {"status": "identity_observed", "profile": {"vlan": 20}}}}}}}}
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        direct = next(row for row in result["differences"] if row["identity"] == "20")
        self.assertEqual(direct["presence"]["right_state"], "individual_only")
        rows.append(rows[0])
        result = compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]
        self.assertEqual(result["left_collection_records"], 2)
        self.assertTrue(result["unqualified_evidence"])

    def test_empty_uncounted_collections_are_not_exact_matches(self):
        bundle = self.fixture()
        rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for row in rows:
            row["effective_view"]["profiles"] = {}
        self.assertEqual(compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]["status"], "unqualified")
        for row in rows:
            row["effective_view"]["count_confirmed"] = True
        self.assertEqual(compare_devices(bundle, "ACCESS_SWITCH", "a", "b")[0]["status"], "exact_match")

    def test_supplemental_browser_lists_and_compares_observed_profiles(self):
        data = self.fixture()
        def captured(*rows):
            return {"status": "response_received", "raw": {"portals": list(rows)}}
        local = {"portal-id": "portal-a", "description": "Local"}
        effective = {"portal-id": "portal-a", "description": "Effective"}
        data["unadapted_profiles"] = {"portals": {"status": "supplemental_raw",
            "library": captured(local), "source_views": [{"persona": "ACCESS_SWITCH",
                "scope": "a", "observed_instances": [], "committed": captured(local),
                "effective": captured(effective, {"portal-id": "portal-b", "enable": False})}]}}
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            name = "config-audit-supplemental.json"
            (Path(directory) / name).write_text(json.dumps(data), encoding="utf-8")
            query = {"snapshot": name, "module": "portals", "persona": "ACCESS_SWITCH", "scope": "a"}
            with patch("aruba_central.central_tool.refresh_configuration_review", side_effect=lambda data: data) as review:
                html = workspace.unadapted(query)
                self.assertIn("Observed profiles", html)
                self.assertIn("Different observed settings", html)
                self.assertIn("One view observed; other unverified", html)
                html = workspace.unadapted({**query, "profile": "portal-a"})
                self.assertIn("Local", html)
                self.assertIn("Effective", html)
                self.assertIn("Back to observed profiles", html)
                self.assertEqual(review.call_count, 1)
                with self.assertRaises(ValueError):
                    workspace.unadapted({**query, "profile": "unknown"})
                html = workspace.unadapted({"snapshot": name, "module": "portals"})
                self.assertIn("Observed profiles", html)
                self.assertIn("portal-a", html)

    def test_home_reuses_small_overview_and_invalidates_on_snapshot_change(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            path = Path(directory) / "config-audit-one.json"
            data = self.fixture()
            data["tenant_name"] = "Customer A"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch("aruba_central.config_app.read_audit", wraps=read_audit) as read:
                self.assertIn("Customer A", workspace.home())
                self.assertIn("Customer A", workspace.home())
                self.assertEqual(read.call_count, 1)
                data["tenant_name"] = "Customer B updated"
                path.write_text(json.dumps(data), encoding="utf-8")
                self.assertIn("Customer B updated", workspace.home())
                self.assertEqual(read.call_count, 2)
                self.assertNotIn("results", workspace._overview_snapshot[1])
                path.unlink()
                with self.assertRaises(ValueError):
                    workspace.snapshot_overview(path.name)
                self.assertEqual(read.call_count, 2)

    def test_engineering_analysis_cache_follows_reviewed_snapshot_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            path = Path(directory) / "config-audit-one.json"
            data = self.fixture()
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch("aruba_central.central_tool.refresh_configuration_review", side_effect=lambda data: data), patch(
                    "aruba_central.advanced_review.advanced_analysis", side_effect=lambda data: {"revision": data.get("extra")}) as analyze:
                first = workspace.reviewed_snapshot(path.name)
                result = workspace.advanced_snapshot(first)
                self.assertIs(result, workspace.advanced_snapshot(first))
                self.assertEqual(analyze.call_count, 1)
                data["extra"] = "changed snapshot"
                path.write_text(json.dumps(data), encoding="utf-8")
                second = workspace.reviewed_snapshot(path.name)
                self.assertEqual(workspace.advanced_snapshot(second), {"revision": "changed snapshot"})
                self.assertEqual(analyze.call_count, 2)
                workspace.advanced_snapshot(first)
                self.assertEqual(analyze.call_count, 3)
                self.assertEqual(workspace.advanced_snapshot(second), {"revision": "changed snapshot"})
                self.assertEqual(analyze.call_count, 3)

    def test_reviewed_snapshot_cache_is_bounded_and_invalidated_by_file_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            one = Path(directory) / "config-audit-one.json"
            two = Path(directory) / "config-audit-two.json"
            one.write_text(json.dumps(self.fixture()), encoding="utf-8")
            two.write_text(json.dumps(self.fixture()), encoding="utf-8")
            with patch("aruba_central.central_tool.refresh_configuration_review", side_effect=lambda data: data) as review:
                first = workspace.reviewed_snapshot(one.name)
                self.assertIs(first, workspace.reviewed_snapshot(one.name))
                self.assertEqual(review.call_count, 1)
                changed = self.fixture()
                changed["extra"] = "changed snapshot"
                one.write_text(json.dumps(changed), encoding="utf-8")
                self.assertEqual(workspace.reviewed_snapshot(one.name)["extra"], "changed snapshot")
                self.assertEqual(review.call_count, 2)
                workspace.reviewed_snapshot(two.name)
                workspace.reviewed_snapshot(one.name)
                self.assertEqual(review.call_count, 4)
                one.unlink()
                with self.assertRaises(ValueError):
                    workspace.reviewed_snapshot(one.name)
                with self.assertRaises(ValueError):
                    workspace.reviewed_snapshot("../outside.json")
                self.assertEqual(review.call_count, 4)

    def test_warm_selected_capture_checks_do_not_list_the_workspace(self):
        from aruba_central.review_dispositions import digest, snapshot_binding
        from test_consolidation import fixture

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            capture = folder / "config-audit-selected.json"
            capture.write_text(json.dumps(fixture()), encoding="utf-8")
            (folder / "config-audit-unrelated.json").write_text("{}", encoding="utf-8")
            workspace = Workspace(folder)
            reviewed = workspace.reviewed_snapshot(capture.name)
            overview = workspace.snapshot_overview(capture.name)
            binding = snapshot_binding(workspace, capture.name, reviewed)
            info = capture.stat()
            self.assertEqual(binding, digest([capture.name, info.st_dev, info.st_ino,
                                              info.st_size, info.st_mtime_ns, info.st_ctime_ns]))
            glob = Path.glob

            def no_capture_listing(path, pattern):
                if path == folder and pattern == "config-audit-*.json":
                    self.fail("A warm exact-capture check re-listed the whole workspace")
                return glob(path, pattern)

            with patch.object(Path, "glob", no_capture_listing):
                self.assertIs(workspace.reviewed_snapshot(capture.name), reviewed)
                self.assertIs(workspace.snapshot_overview(capture.name), overview)
                self.assertEqual(snapshot_binding(workspace, capture.name, reviewed), binding)

    def test_coverage_filters_reuse_matrix_only_for_the_exact_saved_capture(self):
        from aruba_central.coverage_diagnostics import structured_qualification_matrix
        from test_consolidation import fixture

        def bundle(error):
            result = fixture()
            entry = result["results"]["ACCESS_SWITCH"]
            entry["scopes"].append({"id": "3951", "kind": "device", "name": "Synthetic switch"})
            entry["modules"]["layer2-vlan"]["scope_results"].append({
                "scope": "3951", "scope_kind": "device",
                "local_view": {"status": "list_parsed", "profiles": {}, "count_confirmed": True},
                "effective_view": {"status": "request_rejected", "profiles": {}, "http_error": error},
            })
            return json.dumps(result).encode()

        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "config-audit-first.json"
            second = Path(directory) / "config-audit-second.json"
            first.write_bytes(bundle(400))
            second.write_bytes(bundle(503))
            workspace = Workspace(directory)
            with patch("aruba_central.coverage_diagnostics.structured_qualification_matrix",
                       wraps=structured_qualification_matrix) as matrix:
                query = {"snapshot": first.name, "coverage_table": "qualification", "coverage_q": "layer2-vlan"}
                first_view = workspace.coverage(query)
                self.assertEqual(workspace.coverage(query), first_view)
                alternate = workspace.coverage({**query, "coverage_table": "contracts", "coverage_q": "vlan"})
                self.assertNotEqual(alternate, first_view)
                self.assertEqual(matrix.call_count, 1)
                self.assertIn("HTTP 400", first_view)

                other = workspace.coverage({**query, "snapshot": second.name})
                self.assertEqual(matrix.call_count, 2)
                self.assertIn("HTTP 503", other)

                replacement = second.with_suffix(".partial")
                source = bundle(403)
                replacement.write_bytes(source)
                replacement.replace(second)
                replaced = workspace.coverage({**query, "snapshot": second.name})
                self.assertEqual(matrix.call_count, 3)
                self.assertIn("HTTP 403", replaced)
                self.assertNotIn("HTTP 503", replaced)
                self.assertEqual(second.read_bytes(), source)

    def test_snapshot_selection_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "config-audit-one.json").write_text(json.dumps(self.fixture()), encoding="utf-8")
            (path / "other.json").write_text("{}", encoding="utf-8")
            self.assertEqual([p.name for p in audit_files(path)], ["config-audit-one.json"])
            self.assertEqual(read_audit(path, "config-audit-one.json")["schema"], 1)
            with self.assertRaises(ValueError):
                read_audit(path, "../config-audit-one.json")

    def test_snapshot_list_keeps_by_time_then_name_order_and_real_files_only(self):
        import os

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            stamps = {"config-audit-a.json": 3, "config-audit-b.json": 3,
                      "config-audit-newest.json": 4, "config-audit-invalid_name.json": 5}
            for name, stamp in stamps.items():
                target = folder / name
                target.write_text("{}", encoding="utf-8")
                timestamp = 1_700_000_000 + 2 * stamp
                os.utime(target, (timestamp, timestamp))
            (folder / "config-audit-directory.json").mkdir()
            try:
                (folder / "config-audit-link.json").symlink_to(folder / "config-audit-a.json")
                (folder / "config-audit-missing.json").symlink_to(folder / "missing")
            except (OSError, NotImplementedError):
                self.skipTest("Test workspace cannot create symlinks")
            self.assertEqual([p.name for p in audit_files(folder)],
                             ["config-audit-newest.json", "config-audit-b.json", "config-audit-a.json"])

    def test_read_audit_stats_only_the_selected_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            selected = folder / "config-audit-selected.json"
            selected.write_text(json.dumps(self.fixture()), encoding="utf-8")
            (folder / "config-audit-unrelated.json").write_text("{}", encoding="utf-8")
            inspected = []
            real_lstat = Path.lstat

            def track_lstat(path):
                inspected.append(path)
                return real_lstat(path)

            with patch.object(Path, "lstat", track_lstat):
                self.assertEqual(read_audit(folder, selected.name), self.fixture())
            self.assertEqual(inspected, [selected])

    def test_read_audit_requires_an_exact_regular_capture_name(self):
        from aruba_central.config_app import SnapshotReadError

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            selected = folder / "config-audit-Selected.json"
            selected.write_text(json.dumps(self.fixture()), encoding="utf-8")
            (folder / "config-audit-invalid_name.json").write_text(
                json.dumps(self.fixture()), encoding="utf-8")
            (folder / "config-audit-directory.json").mkdir()
            for name in ("config-audit-selected.json", "config-audit-invalid_name.json",
                         "config-audit-directory.json"):
                with self.subTest(name=name), self.assertRaisesRegex(SnapshotReadError, "no longer available"):
                    read_audit(folder, name)

    def test_read_audit_rejects_a_symlink_to_a_valid_capture(self):
        from aruba_central.config_app import SnapshotReadError

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            selected = folder / "config-audit-selected.json"
            selected.write_text(json.dumps(self.fixture()), encoding="utf-8")
            alias = folder / "config-audit-alias.json"
            try:
                alias.symlink_to(selected)
            except (OSError, NotImplementedError):
                self.skipTest("Test workspace cannot create symlinks")
            with self.assertRaisesRegex(SnapshotReadError, "no longer available"):
                read_audit(folder, alias.name)

    def test_selected_capture_opens_while_an_unrelated_capture_is_removed(self):
        from test_consolidation import fixture

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            selected = folder / "config-audit-selected.json"
            old = folder / "config-audit-old.json"
            selected.write_text(json.dumps(fixture()), encoding="utf-8")
            old.write_text("{}", encoding="utf-8")
            real_glob = Path.glob

            def concurrent_removal(path, pattern):
                if path == folder and pattern == "config-audit-*.json" and old.exists():
                    yield old
                    old.unlink()
                    yield selected
                else:
                    yield from real_glob(path, pattern)

            with patch.object(Path, "glob", concurrent_removal):
                reviewed = Workspace(folder).reviewed_snapshot(selected.name)
            self.assertFalse(old.exists())
            self.assertIn("ACCESS_SWITCH", reviewed["results"])

    def test_loopback_access_and_refresh_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = "/" + workspace.token + "/"
            def request(method, path, headers=None, body=None):
                with_connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    with_connection.request(method, path, body=body, headers=headers or {})
                    response = with_connection.getresponse()
                    result = response.status, response.getheader("Cache-Control"), response.read()
                    return result
                finally:
                    with_connection.close()
            try:
                self.assertEqual(request("GET", "/")[0], 404)
                self.assertEqual(request("GET", root, {"Host": "example.com"})[0], 404)
                status, cache, body = request("GET", root)
                self.assertEqual((status, cache), (200, "no-store"))
                self.assertIn(b"Saved snapshots", body)
                self.assertIn(b"async function poll()", body)
                self.assertEqual(request("GET", root + "status", {"Host": "example.com"})[0], 404)
                initial = json.loads(request("GET", root + "status")[2])
                self.assertEqual(initial["state"], "idle")
                self.assertEqual(request("POST", root + "refresh", {"Origin": "https://example.com"})[0], 403)
                same = {"Origin": f"http://127.0.0.1:{server.server_port}",
                        "Content-Type": "application/x-www-form-urlencoded"}
                self.assertIn(workspace.csrf.encode(), body)
                self.assertEqual(request("POST", root + "refresh", same,
                                         urlencode({"csrf": workspace.csrf}))[0], 409)
                self.assertEqual(request("POST", root + "refresh", same,
                                         urlencode({"csrf": "wrong"}))[0], 403)
                opaque = {**same, "Origin": "null", "Sec-Fetch-Site": "same-origin"}
                form = urlencode({"csrf": workspace.csrf, "client_id": "example-id",
                                  "client_secret": "example-secret", "region": "", "depth": "deep"})
                with patch("aruba_central.config_app.credential_refresh", return_value=lambda progress=None: self.fixture()) as factory:
                    self.assertEqual(request("POST", root + "credentials",
                                             {**opaque, "Sec-Fetch-Site": "cross-site"}, form)[0], 403)
                    self.assertEqual(request("POST", root + "credentials",
                                             {**opaque, "Origin": "https://example.com"}, form)[0], 403)
                    self.assertEqual(request("POST", root + "credentials",
                                             {**opaque, "Sec-Fetch-Site": "none"}, form)[0], 403)
                    self.assertEqual(request("POST", root + "credentials", opaque, form)[0], 303)
                    factory.assert_called_once_with("example-id", "example-secret", "", deep_catalog=True)
                    deadline = time.monotonic() + 3
                    while workspace.state == "running" and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertEqual(workspace.state, "complete")
                    finished = json.loads(request("GET", root + "status")[2])
                    self.assertEqual(finished["state"], "complete")
                    self.assertTrue(finished["snapshot"].endswith(".json"))
                    self.assertNotIn("example-secret", json.dumps(finished))
                    self.assertIn(b"Audit complete", request("GET", root)[2])
                    self.assertIn(b"Open new configuration snapshot", request("GET", root)[2])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_coverage_distinguishes_partial_and_unqualified(self):
        from aruba_central.config_app import module_coverage
        bundle = {"results": {"ACCESS_SWITCH": {"modules": {
            "a": {"scope_results": [{"review": {"qualified": True}}]},
            "b": {"scope_results": [{"review": {"qualified": True}}, {"review": {"qualified": False}}]},
            "c": {"scope_results": [{"review": {"qualified": False}}]}}}}}
        rows = {r["module"]: r for r in module_coverage(bundle)}
        self.assertEqual(rows["a"]["status"], "qualified")
        self.assertEqual(rows["b"]["status"], "partial")
        self.assertEqual(rows["c"]["status"], "unqualified")

    def test_tenant_snapshot_names_are_safe_and_preserve_private_label(self):
        from aruba_central.config_app import snapshot_filename, tenant_label
        self.assertEqual(snapshot_filename("20261127-123456-000000", "Example Customer"),
                         "config-audit-Example-Customer-20261127-123456-000000.json")
        self.assertNotIn("/", snapshot_filename("stamp", "../../Customer"))
        self.assertEqual(snapshot_filename("stamp", ""), "config-audit-stamp.json")
        with self.assertRaises(ValueError):
            tenant_label("x\nname")
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, lambda progress=None: self.fixture())
            self.assertTrue(workspace.start_refresh(tenant_name="Example & Customer"))
            deadline = time.monotonic() + 3
            while workspace.state == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            files = audit_files(Path(directory))
            self.assertEqual(len(files), 1)
            self.assertTrue(files[0].name.startswith("config-audit-Example-Customer-"))
            data = read_audit(Path(directory), files[0].name)
            self.assertEqual(data["tenant_name"], "Example & Customer")
            self.assertEqual(data["tenant_name_source"], "operator_label")
            self.assertIn("Example &amp; Customer", workspace.home())
            from aruba_central.coverage_diagnostics import diagnostics
            self.assertNotIn("Example & Customer", json.dumps(diagnostics(data)))

    def test_one_shot_credentials_are_not_saved_or_retained(self):
        from unittest.mock import patch
        from aruba_central.config_app import credential_refresh
        from aruba_central.central_tool import EU_REGIONS
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            with patch("aruba_central.central_tool.detect_region"), patch("aruba_central.central_tool.configuration_audit", return_value=self.fixture()):
                refresh = credential_refresh("test-client-id", "test-secret", EU_REGIONS[0])
                from inspect import getclosurevars
                client = getclosurevars(refresh).nonlocals['client']
                self.assertTrue(workspace.start_refresh(refresh))
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(workspace.state, "complete")
                self.assertIsNone(workspace.refresh)
                self.assertIsNone(client.client_id)
                self.assertIsNone(client.client_secret)
                self.assertIsNone(client.token)
                self.assertFalse(workspace.start_refresh())
                files = audit_files(Path(directory))
                self.assertEqual(len(files), 1)
                self.assertNotIn("test-secret", files[0].read_text())
                self.assertNotIn("test-client-id", workspace.home())
            with self.assertRaises(ValueError):
                credential_refresh("id", "secret", "https://example.com")

    def test_library_comparison_joins_exact_identities_and_qualified_local_bodies(self):
        from aruba_central.config_app import library_profile_comparison
        data = self.fixture()
        data["library"] = {"modules": {"layer2-vlan": {"status": "list_parsed", "profiles": {
            "10": {"vlan": 10, "name": "A", "@": {"source": "shared"}},
            "20": {"vlan": 20, "name": "Other"}}}},
            "assignments": {"rows": [
                {"profile-type": "layer2-vlan", "profile-instance": 10, "scope-id": "a"},
                {"profile-type": "roles", "profile-instance": "10", "scope-id": "a"}]}}
        scopes = data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        scopes[0]["review"] = {"qualified": True, "profiles": [
            {"identity": "10", "local": {"vlan": 10, "name": "A"}}]}
        scopes[1]["review"] = {"qualified": True, "profiles": [
            {"identity": "10", "local": {"vlan": 10, "name": "B"}}]}
        result = library_profile_comparison(data, "layer2-vlan")
        self.assertEqual(len(result["10"]["assignments"]), 1)
        self.assertEqual({v["classification"] for v in result["10"]["local_variants"]},
                         {"exact_match", "different_body"})
        self.assertFalse(result["20"]["assignment_completeness_verified"])
        self.assertEqual(result["20"]["assignments"], [])
        scopes[1]["review"]["qualified"] = False
        self.assertEqual(len(library_profile_comparison(data, "layer2-vlan")["10"]["local_variants"]), 1)

    def test_refresh_inherits_label_from_verified_snapshot_without_second_read(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            data = self.fixture()
            data["tenant_name"] = "Existing customer"
            path = Path(directory) / "config-audit-one.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch("aruba_central.config_app.historical_phase_times", return_value={}), patch(
                    "aruba_central.configuration_history.snapshot_identity_checks") as guard, patch(
                    "aruba_central.config_app.read_audit", wraps=read_audit) as read:
                incoming = self.fixture()
                self.assertTrue(workspace.start_refresh(lambda progress=None: incoming))
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(workspace.status()["state"], "complete")
                self.assertEqual(read.call_count, 1)
                guard.assert_called_once()
                self.assertEqual(incoming["tenant_name"], "Existing customer")
                self.assertTrue(workspace.status()["snapshot"].startswith("config-audit-Existing-customer-"))

    def test_customer_boundary_rejects_unrelated_inventory(self):
        from aruba_central.config_app import verify_workspace_identity, WorkspaceIdentityError
        def capture(serial, region="region", global_id="1"):
            return {"schema": 1, "kind": "configuration_audit", "region": region,
                    "inventory": [{"inventory": {"serial": serial}}],
                    "results": {"ACCESS_SWITCH": {"scopes": [{"kind": "global", "id": global_id}]}}}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            verify_workspace_identity(directory, capture("A"))
            (directory / "config-audit-first.json").write_text(json.dumps(capture("A")))
            verify_workspace_identity(directory, capture("A"))
            for other in (capture("B"), capture("A", "other-region"), capture("A", global_id="2")):
                with self.assertRaises(WorkspaceIdentityError):
                    verify_workspace_identity(directory, other)
            workspace = Workspace(directory)
            self.assertTrue(workspace.start_refresh(lambda progress=None: capture("B")))
            deadline = time.monotonic() + 3
            while workspace.state == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.status()["state"], "failed")
            self.assertIn("separate customer directory", workspace.status()["message"])
            self.assertEqual(len(audit_files(directory)), 1)

    def test_refresh_failure_is_sanitized(self):
        from aruba_central.central_tool import APIError
        def fail(progress=None):
            raise APIError("OAuth", 403)
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, fail)
            self.assertTrue(workspace.start_refresh())
            deadline = time.monotonic() + 3
            while workspace.state == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.status()["state"], "failed")
            self.assertIn("OAuth returned HTTP 403", workspace.status()["message"])
            self.assertIsNone(workspace.status()["snapshot"])
            self.assertEqual(audit_files(Path(directory)), [])

    def test_compact_performance_cache_is_bound_to_snapshot(self):
        from aruba_central.config_app import read_performance, historical_phase_times
        from aruba_central.central_tool import write_private
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-test.json"
            bundle = self.fixture()
            bundle["collection_strategy"] = "deep"
            bundle["keyed_profile_details"] = {"detail_strategy": "adaptive", "actual_reads": 20}
            bundle["collection_timing"] = {"elapsed_before_save_seconds": 60, "phases": [
                {"phase": "Configuration scopes", "seconds": 20},
                {"phase": "Additional profile types", "seconds": 30},
                {"phase": "Profile details", "seconds": 10}]}
            bundle["http_get_transport"] = {"http_get_attempts": 50}
            write_private(path, bundle, compact=True)
            record = read_performance(path)
            self.assertEqual(record["attempts"], 50)
            self.assertTrue(path.with_suffix(".performance.json").exists())
            self.assertEqual(len(audit_files(Path(directory))), 1)
            with patch("aruba_central.config_app._read_performance_snapshot",
                       side_effect=AssertionError("unexpected full snapshot parse")):
                self.assertEqual(read_performance(path), record)
                self.assertEqual(historical_phase_times(Path(directory), "deep")["Profile details"], 10)
                self.assertIn("Collection performance history", Workspace(directory).performance_history())
            path.unlink()
            bundle["http_get_transport"]["http_get_attempts"] = 5000
            write_private(path, bundle, compact=True)
            self.assertEqual(read_performance(path)["attempts"], 5000)

    @staticmethod
    def _replace_performance_capture(path, elapsed):
        staged = path.with_suffix(".fixture")
        staged.write_text(json.dumps({"schema": 1, "kind": "configuration_audit", "results": {},
                                     "collection_timing": {"elapsed_before_save_seconds": elapsed}}),
                          encoding="utf-8")
        staged.replace(path)

    def test_performance_cache_miss_never_stamps_old_measurement_as_replacement(self):
        from aruba_central.config_app import cache_performance, read_performance

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            self._replace_performance_capture(path, 10)
            writes = []

            def interrupted_cache(capture, record, *args, **kwargs):
                writes.append(record["elapsed"])
                if len(writes) == 1:
                    self._replace_performance_capture(capture, 20)
                return cache_performance(capture, record, *args, **kwargs)

            with patch("aruba_central.config_app.cache_performance", side_effect=interrupted_cache):
                self.assertEqual(read_performance(path)["elapsed"], 20)
            self.assertEqual(writes, [10, 20])
            self.assertEqual(read_performance(path)["elapsed"], 20)

    def test_performance_cache_rebuilds_legacy_and_discards_raced_staged_index(self):
        from aruba_central.config_app import performance_fingerprint, read_performance
        from aruba_central.central_tool import write_private

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            sidecar = path.with_suffix(".performance.json")
            self._replace_performance_capture(path, 10)
            sidecar.write_text(json.dumps({"schema": 1, "fingerprint": performance_fingerprint(path),
                                           "record": {"elapsed": 99}}), encoding="utf-8")
            self.assertEqual(read_performance(path)["elapsed"], 10)
            self.assertEqual(json.loads(sidecar.read_text())["schema"], 2)

            self._replace_performance_capture(path, 20)
            changed = False

            def concurrent_stage(destination, data, *args, **kwargs):
                nonlocal changed
                result = write_private(destination, data, *args, **kwargs)
                if not changed:
                    previous = json.loads(sidecar.read_text())
                    self.assertEqual(previous["record"]["elapsed"], 10)
                    self._replace_performance_capture(path, 30)
                    changed = True
                return result

            with patch("aruba_central.central_tool.write_private", side_effect=concurrent_stage):
                self.assertEqual(read_performance(path)["elapsed"], 30)
            self.assertTrue(changed)
            record = json.loads(sidecar.read_text())
            self.assertEqual(record["fingerprint"], performance_fingerprint(path))
            self.assertEqual(record["record"]["elapsed"], 30)
            self.assertTrue(all(not name.name.endswith(".partial") for name in path.parent.iterdir()))

    def test_performance_cache_hit_rechecks_capture_after_reading_sidecar(self):
        from aruba_central.config_app import read_performance

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            self._replace_performance_capture(path, 10)
            self.assertEqual(read_performance(path)["elapsed"], 10)

            original = json.loads
            replaced = False

            def concurrent_read(value, *args, **kwargs):
                nonlocal replaced
                obj = original(value, *args, **kwargs)
                if isinstance(obj, dict) and "fingerprint" in obj and not replaced:
                    self._replace_performance_capture(path, 20)
                    replaced = True
                return obj

            with patch("aruba_central.config_app.json.loads", side_effect=concurrent_read):
                self.assertEqual(read_performance(path)["elapsed"], 20)
            self.assertTrue(replaced)
            self.assertEqual(read_performance(path)["elapsed"], 20)

    def test_performance_file_open_cannot_return_a_different_capture_as_original(self):
        from aruba_central.config_app import _open_performance_file, read_performance

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            self._replace_performance_capture(path, 10)
            replaced = False

            def concurrent_open(candidate, *args, **kwargs):
                nonlocal replaced
                if candidate == path and not replaced:
                    replaced = True
                    self._replace_performance_capture(path, 20)
                return _open_performance_file(candidate, *args, **kwargs)

            with patch("aruba_central.config_app._open_performance_file", side_effect=concurrent_open):
                self.assertEqual(read_performance(path)["elapsed"], 20)
            self.assertTrue(replaced)

    def test_performance_files_are_opened_with_available_regular_file_guards(self):
        import os
        from aruba_central.config_app import _open_performance_file, read_performance

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            self._replace_performance_capture(path, 10)
            flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with patch("aruba_central.config_app.os.open", wraps=os.open) as opened:
                with _open_performance_file(path, "r") as stream:
                    self.assertTrue(stream.read())
            self.assertEqual(opened.call_args.args[1] & flags, flags)
            path.unlink()
            path.mkdir()
            with self.assertRaisesRegex(ValueError, "regular file"):
                read_performance(path)

    def test_performance_read_retries_once_when_capture_keeps_changing(self):
        from aruba_central.config_app import cache_performance, read_performance

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config-audit-fixture.json"
            self._replace_performance_capture(path, 10)
            observed = []

            def unstable_cache(capture, record, *args, **kwargs):
                observed.append(record["elapsed"])
                self._replace_performance_capture(capture, record["elapsed"] + 10)
                return cache_performance(capture, record, *args, **kwargs)

            with patch("aruba_central.config_app.cache_performance", side_effect=unstable_cache):
                with self.assertRaisesRegex(ValueError, "Snapshot changed"):
                    read_performance(path)
            self.assertEqual(observed, [10, 20])
            self.assertEqual(read_performance(path)["elapsed"], 30)

    def test_refresh_published_path_replacement_does_not_inherit_measurement(self):
        import os
        from aruba_central.config_app import read_performance

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, lambda progress=None: self.fixture())
            old_replace = os.replace

            def concurrent_publish(src, dest, *args, **kwargs):
                result = old_replace(src, dest, *args, **kwargs)
                if src.suffix == ".partial" and dest.name.startswith("config-audit-") and dest.suffix == ".json" and not dest.name.endswith(".performance.json"):
                    self._replace_performance_capture(dest, 20)
                return result

            with patch("aruba_central.config_app.os.replace", side_effect=concurrent_publish):
                self.assertTrue(workspace.start_refresh())
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            path, = audit_files(Path(directory))
            self.assertEqual(read_performance(path)["elapsed"], 20)

    def test_refresh_staging_replacement_is_measured_from_persisted_bytes(self):
        from aruba_central.config_app import read_performance
        from aruba_central.central_tool import write_private

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, lambda progress=None: self.fixture())
            saw_replacement = []

            def replace_staging_after_write(dest, data, *args, **kwargs):
                result = write_private(dest, data, *args, **kwargs)
                if dest.name.startswith("config-audit-") and dest.suffix == ".partial" and ".performance.json" not in dest.name:
                    self._replace_performance_capture(dest, 20)
                    saw_replacement.append(True)
                return result

            with patch("aruba_central.central_tool.write_private", side_effect=replace_staging_after_write):
                self.assertTrue(workspace.start_refresh())
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            self.assertEqual(saw_replacement, [True])
            path, = audit_files(Path(directory))
            self.assertEqual(read_performance(path)["elapsed"], 20)

    def test_refresh_cache_ignores_equal_size_and_mtime_staging_rewrite(self):
        import os
        import re
        from aruba_central.config_app import read_performance

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, lambda progress=None: self.fixture())
            old_replace = os.replace
            rewritten = []

            def rewrite_before_rename(src, dest, *args, **kwargs):
                if src.suffix == ".partial" and dest.name.startswith("config-audit-") and dest.suffix == ".json" and not dest.name.endswith(".performance.json"):
                    before = src.stat()
                    payload = src.read_bytes()
                    match = re.search(rb'"elapsed_before_save_seconds":([0-9])([0-9]*\.[0-9]+)', payload)
                    self.assertIsNotNone(match)
                    digit = b"9" if match.group(1) != b"9" else b"8"
                    mutated = payload[:match.start(1)] + digit + payload[match.end(1):]
                    self.assertEqual(len(mutated), len(payload))
                    src.write_bytes(mutated)
                    os.utime(src, ns=(before.st_atime_ns, before.st_mtime_ns))
                    rewritten.append(json.loads(mutated)["collection_timing"]["elapsed_before_save_seconds"])
                return old_replace(src, dest, *args, **kwargs)

            with patch("aruba_central.config_app.os.replace", side_effect=rewrite_before_rename):
                self.assertTrue(workspace.start_refresh())
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            self.assertEqual(len(rewritten), 1)
            path, = audit_files(Path(directory))
            self.assertEqual(read_performance(path)["elapsed"], rewritten[0])

    def test_refresh_indexes_lazily_and_reuses_the_verified_index(self):
        from aruba_central.config_app import read_performance

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory, lambda progress=None: self.fixture())
            with patch("aruba_central.config_app.cache_performance") as eager:
                self.assertTrue(workspace.start_refresh())
                deadline = time.monotonic() + 3
                while workspace.state == "running" and time.monotonic() < deadline:
                    time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            eager.assert_not_called()
            path, = audit_files(Path(directory))
            sidecar = path.with_suffix(".performance.json")
            self.assertFalse(sidecar.exists())
            record = read_performance(path)
            self.assertTrue(sidecar.exists())
            with patch("aruba_central.config_app._read_performance_snapshot",
                       side_effect=AssertionError("stable hit parsed full snapshot")):
                self.assertEqual(read_performance(path), record)

    def test_phase_timing_uses_current_phase_not_total_elapsed(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            workspace.state = "running"
            workspace.started = 100
            with patch("aruba_central.config_app.time.monotonic", return_value=160):
                workspace.update_progress("Discovery", 0, 0, "Inventory")
            with patch("aruba_central.config_app.time.monotonic", return_value=200):
                workspace.update_progress("Profile details", 0, 100, "Details")
            with patch("aruba_central.config_app.time.monotonic", return_value=220):
                workspace.update_progress("Profile details", 40, 100, "Details")
                state = workspace.status()
            self.assertEqual(state["elapsed"], 120)
            self.assertEqual(state["phase_elapsed"], 20)
            self.assertEqual(state["phase_items_per_second"], 2)
            self.assertEqual(state["phase_eta_seconds"], 30)
            self.assertEqual(state["phase_history"], [
                {"phase": "Discovery", "done": 0, "total": 0, "seconds": 40}])
            with patch("aruba_central.config_app.time.monotonic", return_value=230):
                workspace.update_progress("Profile detail expansion", 0, 20, "Expansion")
                self.assertIsNone(workspace.status()["phase_eta_seconds"])
                self.assertEqual(workspace.status()["phase_elapsed"], 0)

    def test_overall_progress_uses_time_weighted_remaining_phases(self):
        from aruba_central.config_app import overall_audit_progress
        history = {"Configuration scopes": 100, "Additional profile types": 300,
                   "Profile details": 200, "Scope hierarchy": 20}
        state = overall_audit_progress("Additional profile types", "deep", history,
                                       250, 150, 50, 100, 100)
        self.assertEqual(state["overall_eta_seconds"], 320)
        self.assertEqual(state["overall_percent"], 43.9)
        self.assertEqual(state["stage"], 6)
        self.assertIsNone(overall_audit_progress("Additional profile types", "deep", {},
                                                250, 150, 50, 100, 100)["overall_percent"])
        self.assertEqual(overall_audit_progress("Saving snapshot", "standard", {},
                                                250, 0, 0, 0, None)["stages"], 14)

    def test_live_module_preview_is_read_only_and_cleared_on_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            release = threading.Event()
            view = {"status": "list_parsed", "profiles": {"dns": {"name": "<private>"}}}
            def refresh(progress=None, module_completed=None):
                module_completed("ACCESS_SWITCH", "dns", {"scope_results": [
                    {"scope": "12", "scope_kind": "device", "local_view": view,
                     "effective_view": view, "review": {"qualified": True}}]},
                    [{"id": "12", "name": "Switch", "kind": "device"}])
                release.wait(3)
                return self.fixture()
            refresh.supports_module_preview = True
            workspace = Workspace(directory, refresh)
            try:
                self.assertTrue(workspace.start_refresh())
                deadline = time.monotonic() + 1
                while workspace.status()["live_module_count"] == 0 and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(workspace.status()["live_module_count"], 1)
                self.assertIn("Browse collected modules", workspace.home())
                html = workspace.live_preview({"persona": "ACCESS_SWITCH", "module": "dns", "scope": "12"})
                self.assertIn("results are incomplete", html)
                self.assertIn("&lt;private&gt;", html)
                self.assertNotIn("<private>", html)
                self.assertEqual(audit_files(Path(directory)), [])
                with self.assertRaises(ValueError):
                    workspace.live_preview({"persona": "ACCESS_SWITCH", "module": "unknown"})
            finally:
                release.set()
            deadline = time.monotonic() + 3
            while workspace.state == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            self.assertEqual(workspace.status()["live_module_count"], 0)
            self.assertIn("Open completed snapshot", workspace.live_preview({}))

    def test_refresh_single_flight_and_saved_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            release = threading.Event()
            def refresh(progress=None):
                progress("Configuration scopes", 2, 5, "ACCESS_SWITCH / layer2-vlan")
                release.wait(2)
                return self.fixture()
            workspace = Workspace(directory, refresh)
            self.assertTrue(workspace.start_refresh())
            self.assertFalse(workspace.start_refresh())
            deadline = time.monotonic() + 1
            while workspace.status()["done"] != 2 and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.status()["done"], 2)
            self.assertEqual(workspace.status()["total"], 5)
            self.assertEqual(workspace.status()["state"], "running")
            release.set()
            deadline = time.monotonic() + 3
            while workspace.state == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(workspace.state, "complete")
            self.assertEqual(len(audit_files(Path(directory))), 1)


if __name__ == "__main__":
    unittest.main()


class DashboardCaptureReuseTests(unittest.TestCase):
    def test_dashboard_and_review_share_one_parse_and_preserve_saved_coverage(self):
        from test_consolidation import fixture
        from unittest.mock import patch
        from aruba_central.config_app import Workspace, read_audit
        import tempfile
        import json
        from pathlib import Path
        data = fixture()
        for entry in data["results"].values():
            for module in entry["modules"].values():
                for scope in module["scope_results"]:
                    scope["review"] = {"qualified": False}
        with tempfile.TemporaryDirectory() as directory:
            one = Path(directory) / "config-audit-one.json"
            two = Path(directory) / "config-audit-two.json"
            one.write_text(json.dumps(data))
            two.write_text(json.dumps(data))
            for dashboard_first in (True, False):
                workspace = Workspace(directory)
                with patch("aruba_central.config_app.read_audit", wraps=read_audit) as read:
                    if dashboard_first:
                        overview = workspace.snapshot_overview(one.name)
                        reviewed = workspace.reviewed_snapshot(one.name)
                    else:
                        reviewed = workspace.reviewed_snapshot(one.name)
                        overview = workspace.snapshot_overview(one.name)
                    self.assertEqual(read.call_count, 1)
                    self.assertEqual(overview["qualified_count"], 0)
                    self.assertTrue(overview["findings_available"])
                    self.assertIs(workspace.reviewed_snapshot(one.name), reviewed)
                    workspace.snapshot_overview(two.name)
                    self.assertEqual(read.call_count, 2)
                    self.assertIsNot(workspace.reviewed_snapshot(two.name), reviewed)
                    self.assertEqual(read.call_count, 2)
                    changed = {**data, "tenant_name": "Updated"}
                    two.write_text(json.dumps(changed))
                    self.assertEqual(workspace.snapshot_overview(two.name)["tenant_name"], "Updated")
                    self.assertEqual(read.call_count, 3)
                    self.assertEqual(workspace.reviewed_snapshot(two.name)["tenant_name"], "Updated")
                    self.assertEqual(read.call_count, 3)

    def test_browser_connection_probe_is_private_and_single_flight(self):
        from aruba_central.config_app import credential_connection_test
        from aruba_central.central_tool import EU_REGIONS,APIError
        from unittest.mock import Mock,patch
        client=Mock(base=EU_REGIONS[1],client_id="PRIVATE-ID",client_secret="PRIVATE-SECRET",token="PRIVATE-TOKEN")
        client.get_transport_metrics.return_value={"http_get_attempts":3}
        with patch("aruba_central.config_app.credential_client",return_value=client),patch("aruba_central.central_tool.detect_region",return_value=EU_REGIONS[1]):
            report=credential_connection_test("id","secret","")
        self.assertEqual(report["status"],"connected")
        self.assertEqual(report["selection"],"automatic")
        self.assertTrue(report["inventory_probe_qualified"])
        self.assertTrue(report["credential_fields_cleared"])
        self.assertEqual(report["http_get_attempts"],3)
        self.assertFalse(report["snapshot_written"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertIsNone(client.token)
        with patch("aruba_central.config_app.credential_client",return_value=client),patch("aruba_central.central_tool.detect_region",side_effect=APIError("PRIVATE",403)):
            report=credential_connection_test("id","secret","")
        self.assertEqual(report["http_status"],403)
        self.assertNotIn("PRIVATE",json.dumps(report))
        with tempfile.TemporaryDirectory() as d:
            workspace=Workspace(d)
            workspace.connection_test_active=True
            self.assertFalse(workspace.start_refresh(lambda:None))
            self.assertIsNone(workspace.test_connection("id","secret",""))
            workspace.connection_test_active=False
            with patch("aruba_central.config_app.credential_connection_test",return_value=report):
                self.assertEqual(workspace.test_connection("id","secret",""),report)
            self.assertFalse(workspace.connection_test_active)
            self.assertFalse(audit_files(Path(d)))

    def test_connection_test_http_route_keeps_credentials_out_of_response(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            workspace=Workspace(d)
            server=ThreadingHTTPServer(("127.0.0.1",0),handler_for(workspace))
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            root="/"+workspace.token+"/"
            form=urlencode({"csrf":workspace.csrf,"client_id":"PRIVATE-ID","client_secret":"PRIVATE-SECRET","region":"",
                            "tenant_name":"PRIVATE-LABEL","depth":"deep","checkpoint":""})
            def request(origin):
                conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                try:
                    conn.request("POST",root+"test-connection",body=form,headers={"Origin":origin,"Content-Type":"application/x-www-form-urlencoded"})
                    res=conn.getresponse()
                    return res.status,res.read()
                finally:conn.close()
            try:
                report={"status":"connected","credential_fields_cleared":True}
                with patch("aruba_central.config_app.credential_connection_test",return_value=report) as probe:
                    self.assertEqual(request("https://example.com")[0],403)
                    probe.assert_not_called()
                    status,body=request(f"http://127.0.0.1:{server.server_port}")
                    self.assertEqual(status,200)
                    self.assertIn(b"Connection test",body)
                    self.assertIn(b"anonymous_browser_connection_acceptance",body)
                    self.assertNotIn(b"PRIVATE",body)
                    probe.assert_called_once_with("PRIVATE-ID","PRIVATE-SECRET","")
                    self.assertFalse(audit_files(Path(d)))
            finally:
                server.shutdown();server.server_close();thread.join()

    def test_connection_test_returns_to_the_selected_existing_snapshot(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            workspace = Workspace(d)
            selected = "config-audit-older.json"
            expected_files = {
                selected: b'{"captured_at":"old"}',
                "config-audit-newer.json": b'{"captured_at":"new"}',
            }
            for name, payload in expected_files.items():
                (workspace.directory / name).write_bytes(payload)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = "/" + workspace.token + "/"

            def request(context=None):
                form = {"csrf": workspace.csrf, "client_id": "SYNTHETIC-ID",
                        "client_secret": "SYNTHETIC-SECRET", "region": "",
                        "tenant_name": "SYNTHETIC-TENANT", "depth": "deep", "checkpoint": ""}
                if context is not None:
                    form["return_snapshot"] = context
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    conn.request("POST", root + "test-connection", body=urlencode(form), headers={
                        "Origin": f"http://127.0.0.1:{server.server_port}",
                        "Content-Type": "application/x-www-form-urlencoded",
                    })
                    response = conn.getresponse()
                    return response.status, response.read().decode("utf-8")
                finally:
                    conn.close()

            try:
                with patch("aruba_central.config_app.credential_connection_test",
                           return_value={"status": "connected"}) as probe:
                    marker = "Return to workspace</a>"
                    for value, expected in ((selected, root + "?snapshot=" + selected),
                                            ("config-audit-unavailable.json", root), (None, root)):
                        with self.subTest(context=value):
                            status, html = request(value)
                            self.assertEqual(status, 200)
                            self.assertIn(f'href="{expected}">{marker}', html)
                            self.assertNotIn("SYNTHETIC-", html)
                    self.assertEqual(probe.call_count, 3)
                self.assertEqual({p.name: p.read_bytes() for p in workspace.directory.iterdir()}, expected_files)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
