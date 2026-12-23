import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from aruba_central.config_app import Workspace
from aruba_central.configuration_history import configuration_drift
from test_configuration_history import snapshot


class DriftWorklistTests(unittest.TestCase):
    def test_full_search_lazy_evidence_export_and_both_file_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            names=["config-audit-before.json","config-audit-after.json"]
            for name,value in zip(names,["old","new"]):
                data=snapshot()
                view=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]["effective_view"]
                view["profiles"].update({str(i):{"vlan":i,"private-setting":value+"-marker-"+str(i)} for i in range(100,220)})
                (Path(directory)/name).write_text(json.dumps(data))
            workspace=Workspace(directory)
            query={"snapshot":names[1],"previous":names[0],"confirmed":"yes"}
            with patch("aruba_central.configuration_history.configuration_drift",wraps=configuration_drift) as compare:
                html=workspace.drift(query)
                self.assertIn("Showing 1–50 of 120",html)
                self.assertNotIn("new-marker-219",html)
                self.assertIn("data-inspect-url",html)
                filtered=workspace.drift({**query,"record_q":"219"})
                self.assertIn("Showing 1–1 of 1",filtered)
                bundle=workspace.reviewed_snapshot(names[1])
                report,binding=workspace.drift_snapshot(names[1],bundle,names[0])
                idx=next(i for i,r in enumerate(report["records"]) if r["identity"]=="219")
                detail=workspace.drift({**query,"detail":"record","index":str(idx),"binding":binding})
                self.assertIn("new-marker-219",detail)
                self.assertNotIn("new-marker-218",detail)
                export=workspace.drift({**query,"export":"1","binding":binding})
                self.assertIn("new-marker-219",export)
                self.assertIn("new-marker-100",export)
                self.assertEqual(compare.call_count,1)
                path=Path(directory)/names[0]
                path.write_text(path.read_text()+" ")
                with self.assertRaises(ValueError):
                    workspace.drift({**query,"detail":"record","index":str(idx),"binding":binding})
                self.assertEqual(compare.call_count,2)


    def test_observed_changes_first_and_gap_filter_retains_exact_details(self):
        with tempfile.TemporaryDirectory() as directory:
            names=["config-audit-before.json","config-audit-after.json"]
            for name,value in zip(names,["old","new"]):
                data=snapshot(value)
                data["results"]["ACCESS_SWITCH"]["modules"]["dns"]={"scope_results":[
                    {"scope":"4","scope_kind":"device","local_view":{"status":"request_rejected"},
                     "effective_view":{"status":"request_rejected"}}]}
                data["unadapted_profiles"]={"example":{"source_views":[
                    {"persona":"ACCESS_SWITCH","scope":"4","effective":{"status":"response_received","raw":{"value":value}}}]}}
                (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            query={"snapshot":names[1],"previous":names[0],"confirmed":"yes"}
            html=w.drift(query)
            self.assertIn("3 observed changes and",html)
            self.assertNotIn("Request rejected to Request rejected",html)
            gaps=w.drift({**query,"record_state":"gaps"})
            self.assertIn("Request rejected to Request rejected",gaps)
            self.assertIn("Showing 1–2 of 2",gaps)
            additional=w.drift({**query,"additional_family":"supplemental","additional_q":"no-match"})
            self.assertIn("No changed or newly unqualified observations for this source",additional)
            with self.assertRaises(ValueError):
                w.drift({**query,"record_state":"invalid"})
