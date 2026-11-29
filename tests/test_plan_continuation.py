import json
import tempfile
import unittest
from pathlib import Path
from html.parser import HTMLParser
from aruba_central.config_app import Workspace
from aruba_central.plan_verification_view import continue_review

class FormParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.fields={}; self.options=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="input" and "name" in a: self.fields[a["name"]]=a
        if tag=="option": self.options.append(a["value"])

class PlanContinuationTests(unittest.TestCase):
    def test_exact_manifest_and_fresh_confirmation_only(self):
        with tempfile.TemporaryDirectory() as directory:
            original="config-audit-original.json"
            after="config-audit-after.json"
            for name in (original,after):
                (Path(directory)/name).write_text("{}")
            w=Workspace(directory)
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":original,"snapshot_binding":"binding","selections":[{"id":"a","destination":None}]}
            html=continue_review(w,{"selection_manifest":manifest,"private_body":"not sent"},after,operation="verify")
            parser=FormParser(); parser.feed(html)
            self.assertEqual(json.loads(parser.fields["manifest"]["value"]),manifest)
            self.assertEqual(parser.fields["operation"]["value"],"verify")
            self.assertEqual(parser.fields["csrf"]["value"],w.csrf)
            self.assertIn("required",parser.fields["confirmed"])
            self.assertNotIn("checked",parser.fields["confirmed"])
            self.assertEqual(parser.options,[after])
            self.assertNotIn("not sent",html)


    def test_continuation_respects_encoded_form_size_not_raw_json_length(self):
        with tempfile.TemporaryDirectory() as directory:
            original = "config-audit-original.json"
            after = "config-audit-after.json"
            for name in (original, after):
                (Path(directory)/name).write_text("{}")
            w = Workspace(directory)
            manifest = {"kind": "consolidation_selection", "snapshot": original,
                        "selections": [{"id": "%" * 9000}]}
            html = continue_review(w, {"selection_manifest": manifest}, after, operation="verify")
            self.assertIn("Encoded selection exceeds the browser form limit", html)
            self.assertNotIn("data-plan-continuation", html)
            manifest["selections"][0]["id"] = "a" * 19000
            html = continue_review(w, {"selection_manifest": manifest}, after, operation="verify")
            self.assertIn("data-plan-continuation", html)
            parser = FormParser()
            parser.feed(html)
            self.assertEqual(json.loads(parser.fields["manifest"]["value"]), manifest)
