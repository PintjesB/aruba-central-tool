"""Loopback workspace security headers, gzip, and static UI asset loading."""
import gzip
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from aruba_central.config_app import Workspace, handler_for
from aruba_central.workspace_ui import CSS, SCRIPT, page
from test_consolidation import fixture


class WorkspaceSecurityTests(unittest.TestCase):
    def test_shared_ui_assets_remain_inlined_for_offline_html(self):
        html = page("Overview", "<p>Saved snapshots</p>")
        self.assertIn(":root", CSS)
        self.assertIn("workspace-inspector", SCRIPT)
        self.assertIn("<style>", html)
        self.assertIn(":root", html)
        self.assertIn("workspace-inspector", html)
        self.assertTrue((Path(__file__).resolve().parents[1] / "aruba_central" / "workspace.css").is_file())
        self.assertTrue((Path(__file__).resolve().parents[1] / "aruba_central" / "workspace.js").is_file())

    def test_security_headers_gzip_and_host_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()), encoding="utf-8")
            workspace = Workspace(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = "/" + workspace.token + "/"

            def request(path, headers=None):
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    connection.request("GET", path, headers=headers or {})
                    response = connection.getresponse()
                    return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read()
                finally:
                    connection.close()

            try:
                status, headers, body = request(root)
                self.assertEqual(status, 200)
                self.assertEqual(headers["cache-control"], "no-store")
                self.assertEqual(headers["x-frame-options"], "DENY")
                self.assertEqual(headers["x-content-type-options"], "nosniff")
                self.assertEqual(headers["referrer-policy"], "same-origin")
                self.assertIn("camera=()", headers["permissions-policy"])
                self.assertEqual(headers["cross-origin-opener-policy"], "same-origin")
                self.assertEqual(headers["cross-origin-resource-policy"], "same-origin")
                self.assertIn("default-src 'none'", headers["content-security-policy"])
                self.assertNotIn("content-encoding", headers)
                self.assertIn(b"Overview", body)
                self.assertEqual(request(root, {"Host": "example.com"})[0], 404)

                status, headers, compressed = request(root, {"Accept-Encoding": "gzip"})
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-encoding"], "gzip")
                self.assertEqual(headers["vary"], "Accept-Encoding")
                html = gzip.decompress(compressed)
                self.assertIn(b"Engineering toolbox", html)
                self.assertLess(len(compressed), len(html))

                status, headers, identity = request(root, {"Accept-Encoding": "identity"})
                self.assertEqual(status, 200)
                self.assertNotIn("content-encoding", headers)
                self.assertIn(b"Overview", identity)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
