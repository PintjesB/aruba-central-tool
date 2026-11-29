import io,unittest,zipfile
from xml.etree import ElementTree as ET
from test_consolidation import fixture
from aruba_central.architecture_report import architecture_report
from aruba_central.private_xlsx import architecture_xlsx,workbook,NS

class PrivateXlsxTests(unittest.TestCase):
    def test_literal_formula_like_value_and_valid_workbook_parts(self):
        data=workbook([("Test",["Value","Count"],[["=HYPERLINK(\"https://example.invalid\")",2]])])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():ET.fromstring(z.read(name))
            sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            self.assertIsNone(sheet.find(".//{"+NS+"}f"))
            self.assertIn("=HYPERLINK",z.read("xl/worksheets/sheet1.xml").decode())
        with zipfile.ZipFile(io.BytesIO(architecture_xlsx(architecture_report(fixture())))) as z:
            self.assertEqual(len([n for n in z.namelist() if n.startswith("xl/worksheets/")]),5)
            self.assertIn("Switch A",z.read("xl/worksheets/sheet2.xml").decode())

    def test_workbook_view_and_excel_limits(self):
        with zipfile.ZipFile(io.BytesIO(workbook([("Valid",["Value"],[])]))) as z:
            root=ET.fromstring(z.read("xl/workbook.xml"))
            self.assertIsNotNone(root.find(".//{"+NS+"}workbookView"))
        for name in ("'Invalid", "Invalid'", "Invalid\x01"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                workbook([(name,["Value"],[])])
        with self.assertRaises(ValueError):
            workbook([("Valid",["Value"],[["😀"*16384]])])
