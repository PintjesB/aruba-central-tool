import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import Mock,MagicMock
from aruba_central.vlan_stream_evidence import EVENT,WRAPPER,message_types,decode_vlan_event,StreamReview,capture_stream

class VlanStreamTests(unittest.TestCase):
    def frame(self,stamp,*,tenant="PRIVATE-TENANT",serial="PRIVATE-SERIAL",vid=20,igmp=None,operation=3,event_id="PRIVATE-EVENT"):
        envelope,wrapper=message_types()
        payload=wrapper()
        vlan=payload.vlan_state
        vlan.operation=operation
        vlan.timestamp.FromDatetime(stamp)
        vlan.tenant_id=tenant
        vlan.serial_number=serial
        vlan.vlan_id=f"{serial}:{vid}"
        vlan.id=vid
        if igmp is not None:vlan.is_igmp_enabled=igmp
        event=envelope(id=event_id,source="PRIVATE-SOURCE",specversion="1.0",type=EVENT)
        event.proto_data.Pack(payload)
        return event.SerializeToString()

    def test_explicit_false_is_not_missing_and_delete_is_not_disabled(self):
        now=datetime.now(timezone.utc)
        review=StreamReview("PRIVATE-SERIAL",{"20","21","22","23"},now)
        for i,(vid,value,op) in enumerate(((20,False,3),(21,None,3),(22,True,1),(23,False,2))):
            review.observe(self.frame(now,vid=vid,igmp=value,operation=op,event_id=str(i)),now)
        result=review.report("connected","time_limit")
        self.assertEqual(result["latest_event_states"],{"igmp_disabled":1,"igmp_not_returned":1,"igmp_enabled":1,"deleted":1})
        self.assertTrue(result["tenant_identity_observed"])
        self.assertNotIn("PRIVATE",str(result))
        self.assertFalse(result["complete_vlan_state_verified"])
        self.assertFalse(result["mld_state_verified"])

    def test_exact_context_freshness_and_tenant_conflict(self):
        now=datetime.now(timezone.utc)
        review=StreamReview("PRIVATE-SERIAL",{"20"},now)
        review.observe(self.frame(now,serial="OTHER",igmp=True),now)
        review.observe(self.frame(now-timedelta(minutes=6),igmp=True),now)
        review.observe(self.frame(now,igmp=False,event_id="a"),now)
        review.observe(self.frame(now,igmp=True,event_id="b",tenant="OTHER"),now)
        result=review.report("connected","time_limit")
        self.assertEqual(result["counts"]["outside_selected_context"],1)
        self.assertEqual(result["counts"]["timestamp_outside_window"],1)
        self.assertEqual(result["latest_event_states"],{"tenant_identity_conflict":1})
        self.assertFalse(result["tenant_identity_observed"])
        self.assertNotIn("OTHER",str(result))

    def test_mirror_subscription_is_bounded_and_only_vlan_type(self):
        now=datetime.now(timezone.utc)
        review=StreamReview("PRIVATE-SERIAL",{"20"},now)
        conn=MagicMock()
        conn.__enter__.return_value.recv.side_effect=[self.frame(now,igmp=True),TimeoutError()]
        connect=Mock(return_value=conn)
        client=Mock(base="https://de2.api.central.arubanetworks.com")
        client._token.return_value="PRIVATE-TOKEN"
        result=capture_stream(client,review,seconds=1,connector=connect)
        self.assertEqual(result["latest_event_states"],{"igmp_enabled":1})
        self.assertEqual(result["central_mutations"],0)
        self.assertNotIn("PRIVATE",str(result))
        self.assertIn("switch-events?event-types=",connect.call_args.args[0])
        from uuid import UUID
        self.assertEqual(UUID(connect.call_args.kwargs["additional_headers"]["Subscriber-Id"]).version,4)
        self.assertEqual(connect.call_args.kwargs["additional_headers"]["Authorization"],"Bearer PRIVATE-TOKEN")

    def test_inventory_only_does_not_prompt_or_authenticate(self):
        import json,sys,tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from aruba_central.vlan_stream_evidence import main
        workspace=Mock()
        workspace.reviewed_snapshot.return_value={"inventory":[{"inventory":{"serialNumber":"PRIVATE-SERIAL","tier":"FOUNDATION_SWITCH_6100"}}]}
        choices=[("ACCESS_SWITCH","1","PRIVATE-SERIAL","PRIVATE-LABEL",{"20"})]
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"report.json"
            with patch.object(sys,"argv",["stream","--directory",d,"--inventory-only","--output",str(output)]),patch("aruba_central.config_app.Workspace",return_value=workspace),patch("aruba_central.config_app.audit_files",return_value=[SimpleNamespace(name="capture")]),patch("aruba_central.review_dispositions.snapshot_binding",return_value="binding"),patch("aruba_central.vlan_stream_evidence.selected_switches",return_value=choices),patch("aruba_central.central_tool.Central") as central,patch("builtins.input") as prompt,patch("aruba_central.vlan_stream_evidence.message_types") as proto:
                self.assertEqual(main(),0)
                central.assert_not_called();prompt.assert_not_called();proto.assert_not_called()
            report=json.loads(output.read_text())
            self.assertEqual(report["tier_observations"],{"foundation":1})
            self.assertNotIn("PRIVATE",str(report))
