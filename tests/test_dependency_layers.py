import unittest
from aruba_central.dependency_impact import dependency_impact
from aruba_central.dependency_layers import dependency_layers
from aruba_central.dependency_layers_view import layered_graph

class DependencyLayersTests(unittest.TestCase):
    def test_bounded_paths_remain_in_one_exact_context(self):
        def edge(a,b,sid="1",status="observed"):
            return {"persona":"ACCESS_SWITCH","scope":sid,"source_view":"effective","source_module":"roles","source":a,"target_module":"roles","target":b,"status":status,"path":["role","reference"]}
        refs=[edge("a","b"),edge("b","c"),edge("c","d"),edge("a","other","2"),edge("b","unknown",status="unresolved")]
        report=dependency_impact(refs,"roles","a")
        graph=dependency_layers(report,"ACCESS_SWITCH","1",depth=2)
        self.assertEqual(graph["layers"],[{"depth":0,"nodes":[("roles","a")]},{"depth":1,"nodes":[("roles","b")]},{"depth":2,"nodes":[("roles","c")]}])
        self.assertEqual(len(graph["edges"]),2)
        self.assertEqual(graph["edge_evidence"][0]["paths"],[["role","reference"]])
        self.assertTrue(dependency_layers(report,"ACCESS_SWITCH","1",depth=2,limit=2)["truncated"])
        html=layered_graph("/","capture",report,"ACCESS_SWITCH","1",depth=2)
        self.assertIn("roles / c",html)
        self.assertIn("role/reference",html)
        self.assertNotIn("roles / other",html)
