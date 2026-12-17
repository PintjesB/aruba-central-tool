import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch
from aruba_central.customer_workspaces import customer_workspaces, customer_handler
from test_wireless_review import fixture


class CustomerWorkspaceTests(unittest.TestCase):
    def test_directories_must_be_existing_disjoint_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a, b = root / "a", root / "b"
            a.mkdir()
            b.mkdir()
            for paths in ([a, a], [root, a], [a, root]):
                with self.assertRaises(ValueError):
                    customer_workspaces(paths)
            hub, workspaces = customer_workspaces([a, b])
            self.assertNotEqual(workspaces[0].token, workspaces[1].token)
            self.assertNotEqual(workspaces[0].csrf, workspaces[1].csrf)
            self.assertNotIn(workspaces[0].token, hub)

    def test_loopback_routing_and_independent_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory)/"Alpha", Path(directory)/"Beta"
            a.mkdir()
            b.mkdir()
            (a/"config-audit-alpha.json").write_text(json.dumps(fixture()))
            (b/"config-audit-beta.json").write_text(json.dumps(fixture()))
            hub, workspaces = customer_workspaces([a,b])
            left, right = workspaces
            server = ThreadingHTTPServer(("127.0.0.1",0),customer_handler(hub,workspaces))
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def request(path, method="GET", form=None, headers=None):
                    connection=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                    try:
                        connection.request(method,path,body=urlencode(form) if form is not None else None,headers=headers or {})
                        response=connection.getresponse()
                        return response.status,response.read().decode()
                    finally:
                        connection.close()
                left_root,right_root=f"/{left.token}/",f"/{right.token}/"
                status,html=request(hub)
                self.assertEqual(status,200)
                self.assertIn("Alpha",html)
                self.assertIn("Beta",html)
                self.assertEqual(request("/")[0],404)
                self.assertEqual(request(hub,headers={"Host":"evil.example"})[0],404)
                status,html=request(left_root)
                self.assertEqual(status,200)
                self.assertIn("config-audit-alpha.json",html)
                self.assertNotIn("config-audit-beta.json",html)
                self.assertIn("Switch customer workspace",html)
                status,html=request(right_root)
                self.assertEqual(status,200)
                self.assertIn("config-audit-beta.json",html)
                self.assertNotIn("config-audit-alpha.json",html)
                self.assertEqual(request(left_root+"report?snapshot=config-audit-beta.json")[0],400)
                headers={"Origin":f"http://127.0.0.1:{server.server_port}","Content-Type":"application/x-www-form-urlencoded"}
                self.assertEqual(request(right_root+"refresh","POST",{"csrf":left.csrf},headers)[0],403)
                left.state="running"
                self.assertEqual(request(right_root+"refresh","POST",{"csrf":right.csrf},headers)[0],409)
                self.assertEqual(json.loads(request(right_root+"status")[1])["state"],"idle")
                self.assertEqual(json.loads(request(left_root+"status")[1])["state"],"running")
                self.assertEqual(request(hub,"POST",{"csrf":left.csrf},headers)[0],403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_recovery_and_storage_errors_use_the_selected_workspace(self):
        from aruba_central.review_dispositions import DispositionStoreError

        with tempfile.TemporaryDirectory() as directory:
            first, selected = Path(directory) / "First", Path(directory) / "Selected"
            first.mkdir()
            selected.mkdir()
            first_file = first / "config-audit-Synthetic-First.json"
            selected_file = selected / "config-audit-Synthetic-Selected.json"
            sample = json.dumps(fixture())
            first_file.write_text(sample, encoding="utf-8")
            selected_file.write_text(sample, encoding="utf-8")
            hub, (left, right) = customer_workspaces([first, selected])
            left_root, right_root = f"/{left.token}/", f"/{right.token}/"
            server = ThreadingHTTPServer(("127.0.0.1", 0), customer_handler(hub, (left, right)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def request(path, method="GET", form=None):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        headers = {}
                        if form is not None:
                            headers = {"Origin": f"http://127.0.0.1:{server.server_port}",
                                       "Content-Type": "application/x-www-form-urlencoded"}
                        connection.request(method, path, body=urlencode(form) if form is not None else None,
                                           headers=headers)
                        response = connection.getresponse()
                        return response.status, response.read().decode()
                    finally:
                        connection.close()

                def assert_selected_navigation(html):
                    self.assertIn(f'href="{right_root}"', html)
                    self.assertNotIn(f'href="{left_root}', html)
                    self.assertNotIn(first_file.name, html)

                unavailable = right_root + "assessment?" + urlencode({
                    "snapshot": "config-audit-Unavailable.json", "mode": "customer-report"})
                status, html = request(unavailable)
                self.assertEqual(status, 400)
                self.assertIn("Snapshot unavailable", html)
                self.assertIn(f'href="{right_root}assessment?snapshot={selected_file.name}&amp;mode=customer-report"', html)
                assert_selected_navigation(html)

                selected_file.unlink()
                unreadable = selected / "config-audit-Unavailable.json"
                unreadable.write_text("synthetic malformed capture", encoding="utf-8")
                status, html = request(unavailable)
                self.assertEqual(status, 400)
                self.assertIn("No other saved snapshot is available", html)
                self.assertNotIn(selected_file.name, html)
                self.assertNotIn("synthetic malformed capture", html)
                assert_selected_navigation(html)
                unreadable.unlink()

                selected_file.write_text(sample, encoding="utf-8")
                with patch.object(right, "assessment", side_effect=DispositionStoreError()) as read:
                    status, html = request(right_root + "assessment?snapshot=" + selected_file.name)
                    self.assertEqual(status, 503)
                    self.assertIn("Local review storage unavailable", html)
                    assert_selected_navigation(html)
                    read.assert_called_once()

                key = "0" * 64
                with patch("aruba_central.review_dispositions.update_disposition",
                           side_effect=DispositionStoreError()) as save:
                    status, html = request(right_root + "review-disposition", "POST", {
                        "csrf": right.csrf, "snapshot": selected_file.name,
                        "key": key, "state": "reviewed", "note": ""})
                    self.assertEqual(status, 503)
                    self.assertIn("Local review storage unavailable", html)
                    assert_selected_navigation(html)
                    save.assert_called_once_with(right, snapshot=selected_file.name, key=key, state="reviewed", note="")

                self.assertEqual(first_file.read_text(encoding="utf-8"), sample)
                self.assertEqual(selected_file.read_text(encoding="utf-8"), sample)
                self.assertEqual({p.name for p in first.iterdir()}, {first_file.name})
                self.assertEqual({p.name for p in selected.iterdir()}, {selected_file.name})
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
