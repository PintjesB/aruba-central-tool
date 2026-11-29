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

    def test_audit_collection_export_separates_evidence(self):
        from aruba_central.audit_rule_collection_view import EXAMPLE
        from aruba_central.audit_rule_collections import evaluate_collection
        from aruba_central.private_xlsx import audit_collection_xlsx
        report=evaluate_collection(fixture(),EXAMPLE)
        with zipfile.ZipFile(io.BytesIO(audit_collection_xlsx("capture.json",EXAMPLE,report))) as z:
            for name in z.namelist():ET.fromstring(z.read(name))
            self.assertIn("Observations",z.read("xl/workbook.xml").decode())
            self.assertIn("matches_rule",z.read("xl/worksheets/sheet4.xml").decode())
            self.assertIn("empty_object",z.read("xl/worksheets/sheet3.xml").decode())

    def test_assignment_matrix_excel_preserves_window_and_unknowns(self):
        from aruba_central.assignment_matrix import assignment_matrix
        from aruba_central.private_xlsx import assignment_matrix_xlsx
        report=assignment_matrix(fixture(),"ACCESS_SWITCH","layer2-vlan",profile_filter="30")
        with zipfile.ZipFile(io.BytesIO(assignment_matrix_xlsx("capture.json","ACCESS_SWITCH","layer2-vlan",report,profile_filter="30"))) as z:
            for name in z.namelist():ET.fromstring(z.read(name))
            sheet=z.read("xl/worksheets/sheet2.xml").decode()
            self.assertIn("matching_body",sheet)
            self.assertIn("unqualified",sheet)
            self.assertIn("Current bounded matrix window",z.read("xl/worksheets/sheet1.xml").decode())
