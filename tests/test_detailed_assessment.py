import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from aruba_central.customer_report_export import export_customer_reports
from aruba_central.detailed_assessment import expanded_differences, display_value, workbook_parts
from aruba_central.private_xlsx import NS
from test_consolidation import fixture


class DetailedAssessmentTests(unittest.TestCase):
    def test_actual_named_variants_and_private_offline_export(self):
        data=fixture()
        rows=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows[2]["effective_view"]["profiles"]["10"]["secret"]="SECRET-A"
        rows[3]["effective_view"]["profiles"]["10"]["secret"]="SECRET-B"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            capture=root/"config-audit-example.json"
            capture.write_text(json.dumps(data))
            out=root/"reports"
            with patch("aruba_central.central_tool.Central.get",side_effect=AssertionError("Unexpected Central GET")):
                report=export_customer_reports(root,out,detailed=True)
            self.assertTrue(report["detailed_html_written"])
            self.assertEqual(report["central_api_requests"],0)
            self.assertEqual(report["detailed_tables"],11)
            html=(out/"engineering-assessment.html").read_text(encoding="utf-8")
            self.assertIn("Divergent policy variants",html)
            self.assertIn("Switch A",html)
            self.assertIn("Switch B",html)
            self.assertIn("Different",html)
            self.assertIn("/secret",html)
            self.assertNotIn("SECRET-A",html)
            self.assertNotIn("SECRET-B",html)
            self.assertNotIn("Switch A",(out/"customer-assessment.html").read_text(encoding="utf-8"))
            with ZipFile(out/"engineering-assessment.xlsx") as z:
                self.assertIsNone(z.testzip())
                for name in z.namelist():
                    ET.fromstring(z.read(name))
                sheet=z.read("xl/worksheets/sheet4.xml").decode()
                self.assertIn("/secret",sheet)
                self.assertNotIn("SECRET-A",sheet)
                self.assertIn("Variant differences",z.read("xl/workbook.xml").decode())
                self.assertIsNone(ET.fromstring(sheet).find(".//{"+NS+"}f"))

    def test_ordered_rule_position_and_missing_types_remain_explicit(self):
        left={"rules":[{"action":{"type":"ALLOW"}},{"enable":False}]}
        right={"rules":[{"action":{"type":"DENY"}},{"enable":None},{"password":"SECRET"}]}
        diffs=list(expanded_differences(left,right))
        self.assertEqual(diffs[0]["path"],["rules",0,"action","type"])
        self.assertEqual(display_value(diffs[0],"local"),'"ALLOW"')
        self.assertEqual(display_value(diffs[1],"local"),"false")
        self.assertEqual(display_value(diffs[1],"reference"),"Null")
        self.assertEqual(display_value(diffs[2],"local"),"Not returned")
        self.assertNotIn("SECRET",display_value(diffs[2],"reference"))

    def test_large_tables_split_without_losing_rows(self):
        section=("Test","Test","Explanation",["ID","Value"],[[n,"x"] for n in range(20)])
        with patch("aruba_central.detailed_assessment.WORKBOOK_CELL_LIMIT",30):
            parts=workbook_parts([section],"test")
        exported=[r for p in parts for name,_,rows in p if name=="Test" for r in rows]
        self.assertEqual(exported,section[-1])
        self.assertGreater(len(parts),1)
