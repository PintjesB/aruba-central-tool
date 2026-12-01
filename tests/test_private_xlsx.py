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
            summary=z.read("xl/worksheets/sheet2.xml").decode()
            self.assertIn("Inspected without result rows",summary)
            self.assertIn("Selected not inspected",summary)
            self.assertIn("Unparsed collections",summary)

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

    def test_project_review_excel_reconstructs_real_selection(self):
        import json,tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.combined_optimizer import combined_optimization
        from aruba_central.review_manifest import reconstruct_selection
        from aruba_central.private_xlsx import project_review_xlsx
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            w=Workspace(d)
            plan=reconstruct_selection(w,combined_optimization(w,name,w.reviewed_snapshot(name))["manifest"])
            with zipfile.ZipFile(io.BytesIO(project_review_xlsx({"name":"Test project","note":"Review"},plan))) as z:
                for filename in z.namelist():ET.fromstring(z.read(filename))
                self.assertIn("Test project",z.read("xl/worksheets/sheet1.xml").decode())
                self.assertIn("Prerequisites",z.read("xl/workbook.xml").decode())
                self.assertIn("Transitive prerequisites",z.read("xl/workbook.xml").decode())
                self.assertIn("Review contexts",z.read("xl/workbook.xml").decode())
                self.assertIn("Cleanup review order",z.read("xl/worksheets/sheet2.xml").decode())
                self.assertIn("Prerequisites truncated",z.read("xl/worksheets/sheet2.xml").decode())


    def test_consistency_workbook_preserves_evidence_and_variant_membership(self):
        from aruba_central.family_consistency import family_consistency
        from aruba_central.private_xlsx import consistency_xlsx
        report=family_consistency(fixture(),"ACCESS_SWITCH","layer2-vlan",keyword="10")
        with zipfile.ZipFile(io.BytesIO(consistency_xlsx("capture.json","ACCESS_SWITCH","layer2-vlan",report,keyword="10"))) as z:
            for name in z.namelist():ET.fromstring(z.read(name))
            self.assertIn("Variant membership",z.read("xl/workbook.xml").decode())
            self.assertIn("unqualified",z.read("xl/worksheets/sheet4.xml").decode())
            self.assertIn("Current bounded window",z.read("xl/worksheets/sheet1.xml").decode())


    def test_customer_assessment_workbook_contains_only_aggregate_evidence(self):
        import tempfile,json
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.private_xlsx import customer_assessment_xlsx
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            w=Workspace(d)
            report=w.assessment_snapshot(w.reviewed_snapshot(name))
            with zipfile.ZipFile(io.BytesIO(customer_assessment_xlsx(report))) as z:
                for name in z.namelist():ET.fromstring(z.read(name))
                self.assertIn("Evidence gaps",z.read("xl/workbook.xml").decode())
                self.assertIn("Profiles with returned field differences",z.read("xl/worksheets/sheet2.xml").decode())
                gaps = z.read("xl/worksheets/sheet3.xml").decode()
                self.assertIn("Reference observations requiring investigation",gaps)
                self.assertIn("Contextual reference observations",gaps)
                self.assertIn("Evidence-only variant groups",gaps)
                self.assertNotIn("Switch A",str([z.read(n) for n in z.namelist()]))

    def test_all_workbooks_have_literal_headers_and_bounded_content_widths(self):
        data=workbook([("Test",["Field","Count"],[["X"*500,2]])])
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            styles=ET.fromstring(archive.read("xl/styles.xml"))
            self.assertEqual(styles.find("{"+NS+"}cellXfs").get("count"),"2")
            sheet=ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            columns=sheet.findall(".//{"+NS+"}col")
            self.assertEqual(columns[0].get("width"),"60")
            self.assertEqual(sheet.find(".//{"+NS+"}c").get("s"),"1")
            self.assertIn("styles.xml",archive.read("xl/_rels/workbook.xml.rels").decode())


    def test_customer_qualification_export_separates_current_candidates_from_scope_only_totals(self):
        from aruba_central.customer_qualification_report import customer_qualification
        from aruba_central.private_xlsx import customer_assessment_xlsx
        from aruba_central.assessment_review import assessment
        bundle=fixture()
        detail=customer_qualification(bundle)
        self.assertEqual(detail["totals"][1],sum(row[1] for row in detail["rows"]))
        self.assertEqual(detail["totals"][1],sum(detail["totals"][2:8]))
        with zipfile.ZipFile(io.BytesIO(customer_assessment_xlsx(assessment(bundle),bundle=bundle))) as z:
            self.assertIn("Module qualification",z.read("xl/workbook.xml").decode())
            self.assertIn("historical observed scope-only denominator",z.read("xl/worksheets/sheet4.xml").decode())
            self.assertIn("Unqualified empty",z.read("xl/worksheets/sheet5.xml").decode())
            self.assertNotIn("Switch A",str([z.read(n) for n in z.namelist()]))


    def test_customer_workbook_visual_roles_wrapped_notes_and_native_data_bars(self):
        from aruba_central.private_xlsx import customer_assessment_xlsx
        from aruba_central.assessment_review import assessment
        bundle=fixture()
        ns={"s":NS}
        with zipfile.ZipFile(io.BytesIO(customer_assessment_xlsx(assessment(bundle),bundle=bundle))) as z:
            styles=ET.fromstring(z.read("xl/styles.xml"))
            self.assertEqual(styles.find("s:cellXfs",ns).get("count"),"11")
            for filename in z.namelist():ET.fromstring(z.read(filename))
            overview=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(overview.find("s:sheetViews/s:sheetView",ns).get("showGridLines"),"0")
            self.assertIn("Named count-confirmed share",z.read("xl/worksheets/sheet1.xml").decode())
            for i,label in ((2,"Recommended action"),(3,"Required review")):
                sheet=ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))
                self.assertIsNotNone(sheet.find("s:conditionalFormatting/s:cfRule/s:dataBar",ns))
                self.assertIn(label,z.read(f"xl/worksheets/sheet{i}.xml").decode())
            module=ET.fromstring(z.read("xl/worksheets/sheet5.xml"))
            self.assertEqual(module.find("s:sheetViews/s:sheetView/s:pane",ns).get("topLeftCell"),"A3")
            self.assertTrue(all(cf.get("sqref").split(":")[0].endswith("3") for cf in module.findall("s:conditionalFormatting",ns)))
            self.assertEqual(len(module.findall("s:conditionalFormatting",ns)),7)
            self.assertNotIn("Switch A",str([z.read(n) for n in z.namelist()]))
