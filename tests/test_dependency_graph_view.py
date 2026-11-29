import unittest
from aruba_central.dependency_graph_view import graph_neighbors,dependency_graph

class DependencyGraphTests(unittest.TestCase):
    def test_only_resolved_exact_context_edges_are_drawn(self):
        def ref(source,target,scope,status="observed"):
            return {"persona":"ACCESS_SWITCH","scope":scope,"source_view":"effective","source_module":"roles","source":source,
                    "target_module":"roles","target":target,"status":status}
        report={"module":"roles","identity":"root","direct":[ref("a","root","1"),ref("root","b","1"),ref("root","secret","2"),ref("root","unqualified","1","unresolved")]}
        nodes=graph_neighbors(report,"ACCESS_SWITCH","1")
        self.assertEqual(nodes["consumers"],[("roles","a")])
        self.assertEqual(nodes["dependencies"],[("roles","b")])
        html=dependency_graph("/","capture",report,"ACCESS_SWITCH","1")
        self.assertIn("<svg",html)
        self.assertNotIn("secret",html)
        self.assertNotIn(">unqualified</text>",html)
