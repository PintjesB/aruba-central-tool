import tempfile
import unittest
from pathlib import Path
from aruba_central.local_port_templates import save_template,read_template,list_templates,delete_template

class LocalPortTemplateTests(unittest.TestCase):
    def test_private_round_trip_and_invalid_templates(self):
        with tempfile.TemporaryDirectory() as directory:
            doc={"schema":1,"kind":"literal_port_template","name":"Access ports","fields":{"mtu":1500}}
            identity=save_template(directory,doc)
            self.assertEqual(read_template(directory,identity),doc)
            self.assertEqual(list_templates(directory),[{"id":identity,"name":"Access ports","fields":1}])
            for fields in ({"routing":True},{"mtu":float("nan")},{}, {"description":"not portable"}):
                with self.assertRaises(ValueError):save_template(directory,{**doc,"fields":fields})
            with self.assertRaises(ValueError):read_template(directory,"../outside")
            delete_template(directory,identity)
            self.assertEqual(list_templates(directory),[])
            self.assertEqual(list(Path(directory).iterdir()),[])
