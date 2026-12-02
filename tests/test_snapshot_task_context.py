"""Snapshot transitions retain a catalog task, not capture-bound context."""
import unittest
from pathlib import Path
from html.parser import HTMLParser

from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from aruba_central.workspace_ui import snapshot_picker


class HiddenFields(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("type") == "hidden":
            self.fields[attrs["name"]] = attrs["value"]


class SnapshotTaskContextTests(unittest.TestCase):
    def test_all_catalog_task_modes(self):
        entries = tuple(entry for _, group in NAVIGATION for entry in group) + WORKBENCHES + QUICK_WORKBENCHES
        files = [Path("config-audit-one.json"), Path("config-audit-two.json")]
        for route, label, _, _, _, params in entries:
            if not params:
                continue
            with self.subTest(task=label):
                query = {**params, "scope":"old-id", "q":"old text", "export":"1", "identity":"old-profile"}
                actual = HiddenFields(snapshot_picker("/", route, files, files[0].name, query=query)).fields
                self.assertEqual(actual, params)

    def test_unrecognized_mode_is_not_propagated(self):
        files = [Path("config-audit-one.json")]
        for query in ({"mode":"wireless","workflow":"flow"}, {"mode":"<script>"}, {"scope":"old-id"}):
            with self.subTest(query=query):
                self.assertEqual(HiddenFields(snapshot_picker("/", "library", files, files[0].name, query=query)).fields, {})

    def test_entity_search_alias(self):
        files = [Path("config-audit-one.json")]
        self.assertEqual(HiddenFields(snapshot_picker("/", "report", files, files[0].name, query={"mode":"entities"})).fields, {"mode":"entities"})
