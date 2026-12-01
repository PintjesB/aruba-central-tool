import json
import unittest
from unittest.mock import Mock
from aruba_central.deployed_role_probe import COMMAND, parse_local_role, parse_running_role, probe


class DeployedRoleTests(unittest.TestCase):
    def test_exact_local_role_and_separate_attributes(self):
        output = "Role Information:\nName : Other\nType : local\nAccess VLAN : 12\nName : Printer\nType : local\nAccess VLAN : 37\nAccess VLAN Name : Old\n"
        self.assertEqual(parse_local_role(output, "Printer"), {
            "status":"role_observed", "access_vlan_id":"37", "access_vlan_name":"Old", "vlan_group_name":None})
        self.assertEqual(parse_local_role(output, "printer")["status"], "role_not_observed")
        self.assertEqual(parse_local_role(output.replace("Name : Other", "Name : Printer"), "Printer")["status"], "identity_ambiguous")
        self.assertEqual(parse_local_role(output.replace("37", "37-39"), "Printer")["status"], "access_vlan_unqualified")
        self.assertEqual(parse_local_role("Name : Printer\nType : local", "Printer")["status"], "schema_unqualified")
        self.assertEqual(parse_local_role(output.replace("Type : local", "Type : radius"), "Printer")["status"], "identity_unqualified")

    def test_running_role_exact_block_only(self):
        output = "Current configuration:\nport-access role Other\n    vlan access 12\nport-access role Printer\n    vlan access 37\n    vlan access name Old\ninterface 1/1/1\n    vlan access 55\n"
        self.assertEqual(parse_running_role(output, "Printer"), {
            "status": "running_role_observed", "access_vlan_id": "37",
            "access_vlan_name": "Old", "vlan_group_name": None})
        self.assertEqual(parse_running_role(output, "printer")["status"], "role_not_observed")
        self.assertEqual(parse_running_role(output.replace("role Other", "role Printer"), "Printer")["status"], "identity_ambiguous")
        self.assertEqual(parse_running_role(output.replace("vlan access 37", "vlan access 37-39"), "Printer")["status"], "access_vlan_unqualified")

    def test_bounded_probe_only_exact_listed_command_and_anonymous_summary(self):
        scope={"id":"11","kind":"device","metadata":{"serialNumber":"TESTSERIAL"}}
        bundle={"region":"region","results":{"ACCESS_SWITCH":{"scopes":[scope]}}}
        row={"source_module":"roles","source":"Private-role","persona":"ACCESS_SWITCH","scope":"11",
             "source_scope_kind":"device","source_view":"effective","path":["vlan-parameters","access-vlan-name"],
             "target_module":"layer2-vlan","target":None,"status":"unresolved",
             "role_vlan_name_review":{"configured_name":"Private-name","numeric_wired_access_vlan":"37","status":"no_observed_candidate"}}
        client=Mock(base="region")
        client.get.return_value={"commands":[COMMAND]}
        client.show_vlan_command.return_value={"status":"completed","result":{"output":{"results":[{
            "command":COMMAND,"output":"Role Information:\nName : Private-role\nType : local\nAccess VLAN : 37\n"}]}}}
        report=probe(client,bundle,[row],discover=lambda *_:bundle["results"])
        self.assertEqual(report["outcomes"]["numeric_id_matches_wired_field"],1)
        self.assertEqual(report["outcomes"]["numeric_id_without_name_or_group"],1)
        self.assertEqual(report["outcomes"]["matching_wired_id_without_name_or_group"],1)
        self.assertEqual(report["outcomes"]["name_matches_generic_field"],0)
        self.assertEqual(report["read_only_troubleshooting_submissions"],1)
        self.assertFalse(report["safe_to_apply"])
        self.assertNotIn("Private",json.dumps(report))
        self.assertNotIn("TESTSERIAL",json.dumps(report))
        client.show_vlan_command.assert_called_once_with("TESTSERIAL",COMMAND)
        client.show_vlan_command.reset_mock()
        client.get.return_value={"commands":["show vlan"]}
        report=probe(client,bundle,[row],discover=lambda *_:bundle["results"])
        self.assertEqual(report["outcomes"]["command_not_listed"],1)
        client.show_vlan_command.assert_not_called()


        client.get.return_value = {"commands": ["show running-config"]}
        client.show_vlan_command.return_value = {"status": "completed", "result": {"output": {"results": [{
            "command": "show running-config", "output": "port-access role Private-role\n    vlan access 37\ninterface 1/1/1\n    vlan access 99\n"}]}}}
        report = probe(client, bundle, [row], discover=lambda *_: bundle["results"])
        self.assertEqual(report["outcomes"]["running_config_numeric_id_matches"], 1)
        self.assertNotIn("matching_wired_id_without_name_or_group", report["outcomes"])
        self.assertEqual(report["read_only_troubleshooting_submissions"], 1)
        self.assertNotIn("Private", json.dumps(report))
        self.assertFalse(report["safe_to_apply"])
        client.show_vlan_command.assert_called_once_with("TESTSERIAL", "show running-config")
