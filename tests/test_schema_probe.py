import json
import unittest
from aruba_central.schema_probe import schema_probe
from aruba_central.central_tool import field_differences


class SchemaProbeTests(unittest.TestCase):
    def test_exact_schema_tokens_without_configuration_values(self):
        profile={"servers":[{"name":"private-server","address":"192.0.2.1"}]}
        read={"status":"identity_observed","profile":profile,
              "differences":field_differences({**profile,"server-count":1},profile)}
        modules={"server-groups":{"private-group":{"library":read}}}
        bundle={"keyed_profile_details":{"profiles":{"Library":{"":modules}}}}
        groups=[{"service_definition_evidence":[{"location":{"name":"private-location"},"references":[
            {"status":"service_schema_unqualified","definition":{"name":"private-service","description":"private-description",
                "protocol":6,"port-range":{"operator":"COMPARISON_OTHER","min":12345,"max":54321}}}]}],
            "transport_evidence":[{"source_port":{"state":"unqualified"},"destination_port":{"state":"not_specified"},
                "transport":{"source-port":{"min":12345,"max":12345}}}]}]
        report=schema_probe(bundle,groups)
        self.assertEqual(report["server_group_integer_fields"][0]["field"],"server-count")
        self.assertEqual(report["service_definition_shapes"][0]["port_range"]["operator_token"],"COMPARISON_OTHER")
        self.assertEqual(report["transport_clause_shapes"][0]["bound_relationship"],"equal")
        payload=json.dumps(report)
        for value in ("private-server","private-group","private-location","private-service","private-description","192.0.2.1","12345","54321"):
            self.assertNotIn(value,payload)
        self.assertTrue(report["review_before_sharing"])
        self.assertFalse(report["safe_to_apply"])
