"""The acceptance register must account for every open original milestone."""
import json
from pathlib import Path
import unittest

DOCS=Path(__file__).resolve().parents[1]/"docs"


class RoadmapAcceptanceRegisterTests(unittest.TestCase):
    def test_exact_original_requirements_and_count(self):
        roadmap=(DOCS/"ROADMAP.md").read_text(encoding="utf-8").splitlines()
        register=json.loads((DOCS/"roadmap-acceptance-register.json").read_text(encoding="utf-8"))
        accepted=sum(line.startswith("- [x]") for line in roadmap)
        open_items=[line[6:] for line in roadmap if line.startswith("- [ ]")]
        self.assertEqual(register["baseline"],{"accepted":accepted,"total":accepted+len(open_items)})
        self.assertEqual([entry["original"] for entry in register["entries"]],open_items)

    def test_all_remaining_items_have_explicit_qualification_dependencies(self):
        register=json.loads((DOCS/"roadmap-acceptance-register.json").read_text(encoding="utf-8"))
        entries=register["entries"]
        gates=register["gates"]
        ids=[item["id"] for item in entries]
        gate_ids=[gate["id"] for gate in gates]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(len(gate_ids),len(set(gate_ids)))
        self.assertEqual({gate for entry in entries for gate in entry["gates"]},set(gate_ids))
        for entry in entries:
            self.assertTrue(entry["gates"] and entry["evidence"] and entry["remaining"])
            self.assertIn(entry["implementation"],register["status_definitions"])
        for gate in gates:
            self.assertTrue(gate["next"])
            self.assertIn(gate["state"],{"needs_authoritative_evidence","blocked_vendor",
                "blocked_access_or_contract","blocked_lab","needs_operator","qualified_tested_contract"})
