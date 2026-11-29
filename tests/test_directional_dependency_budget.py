import unittest
from aruba_central.dependency_impact import dependency_impact

class DirectionalDependencyTests(unittest.TestCase):
    def test_downstream_paths_do_not_lose_budget_to_incoming_edges(self):
        def edge(source,target):
            return {"persona":"ACCESS_SWITCH","scope":"1","source_module":"roles","source":source,
                    "target_module":"roles","target":target,"source_view":"effective","status":"observed"}
        refs=[edge("consumer"+str(i),"root") for i in range(5)]+[edge("root","target")]
        report=dependency_impact(refs,"roles","root",limit=1,direction="dependencies")
        self.assertEqual([(r["direction"],r["identity"]) for r in report["paths"]],[("dependencies","target")])
        self.assertFalse(report["truncated"])
        self.assertEqual(len(report["direct"]),6)
        with self.assertRaises(ValueError):
            dependency_impact(refs,"roles","root",direction="invalid")
