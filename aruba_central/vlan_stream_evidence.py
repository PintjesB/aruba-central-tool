"""Opt-in, bounded Central switch VLAN stream qualification; no configuration writes.

Published schemas: New Central CloudEvents and SW Monitoring. Only the exact
VLAN event type and documented Any wrapper are decoded. Optional dependencies
are loaded locally; normal collection and the web UI remain dependency-free.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import getpass
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urlencode
from uuid import uuid4

EVENT="com.hpe.greenlake.network-monitoring.v1.switch-vlan.state"
WRAPPER="network_monitoring.switch.v1.StreamSwitchMessage"

def message_types():
    # A wire-compatible subset of the published messages. Proto2 presence
    # tracks omitted proto3 optional fields, including explicitly false booleans.
    return _message_types()

from functools import lru_cache
@lru_cache(maxsize=1)
def _message_types():
    from google.protobuf import any_pb2,timestamp_pb2,descriptor_pb2,descriptor_pool,message_factory
    pool=descriptor_pool.DescriptorPool()
    for module in (any_pb2,timestamp_pb2):
        pool.AddSerializedFile(module.DESCRIPTOR.serialized_pb)
    F=descriptor_pb2.FieldDescriptorProto
    def field(msg,name,number,kind,type_name=None,oneof=None):
        f=msg.field.add(name=name,number=number,label=F.LABEL_OPTIONAL,type=kind)
        if type_name:f.type_name=type_name
        if oneof is not None:f.oneof_index=oneof
    envelope=descriptor_pb2.FileDescriptorProto(name="central_event_subset.proto",package="cloudevents.v1",syntax="proto2")
    envelope.dependency.append("google/protobuf/any.proto")
    msg=envelope.message_type.add(name="CloudEvent")
    for n,key in enumerate(("id","source","specversion","type"),1):field(msg,key,n,F.TYPE_STRING)
    msg.oneof_decl.add(name="data")
    field(msg,"binary_data",6,F.TYPE_BYTES,oneof=0)
    field(msg,"text_data",7,F.TYPE_STRING,oneof=0)
    field(msg,"proto_data",8,F.TYPE_MESSAGE,".google.protobuf.Any",oneof=0)
    pool.Add(envelope)
    sw=descriptor_pb2.FileDescriptorProto(name="central_vlan_subset.proto",package="network_monitoring.switch.v1",syntax="proto2")
    sw.dependency.append("google/protobuf/timestamp.proto")
    msg=sw.message_type.add(name="Vlan")
    field(msg,"operation",1,F.TYPE_INT32)
    field(msg,"timestamp",2,F.TYPE_MESSAGE,".google.protobuf.Timestamp")
    field(msg,"tenant_id",3,F.TYPE_STRING)
    field(msg,"serial_number",4,F.TYPE_STRING)
    field(msg,"vlan_id",7,F.TYPE_STRING)
    field(msg,"id",8,F.TYPE_UINT32)
    field(msg,"is_igmp_enabled",17,F.TYPE_BOOL)
    wrapper=sw.message_type.add(name="StreamSwitchMessage")
    wrapper.oneof_decl.add(name="switch_event")
    for n in range(1,9):
        if n==4:field(wrapper,"vlan_state",4,F.TYPE_MESSAGE,".network_monitoring.switch.v1.Vlan",oneof=0)
        else:field(wrapper,"other_"+str(n),n,F.TYPE_BYTES,oneof=0)
    pool.Add(sw)
    return tuple(message_factory.GetMessageClass(pool.FindMessageTypeByName(name)) for name in ("cloudevents.v1.CloudEvent",WRAPPER))

def decode_vlan_event(frame):
    from google.protobuf.message import DecodeError
    if not isinstance(frame,bytes) or not 0<len(frame)<=1024*1024:return "invalid_frame",None
    envelope,wrapper=message_types()
    try:
        event=envelope.FromString(frame)
        if event.type!=EVENT:return "other_event_type",None
        if not event.id or not event.source or event.specversion!="1.0" or event.WhichOneof("data")!="proto_data":
            return "envelope_unqualified",None
        if event.proto_data.type_url.rsplit("/",1)[-1]!=WRAPPER:return "wrapper_unqualified",None
        payload=wrapper.FromString(event.proto_data.value)
        if payload.WhichOneof("switch_event")!="vlan_state":return "wrapper_unqualified",None
        vlan=payload.vlan_state
        if (not vlan.tenant_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",vlan.serial_number)
                or not vlan.HasField("id") or not 1<=vlan.id<=4094
                or vlan.vlan_id!=f"{vlan.serial_number}:{vlan.id}" or not vlan.HasField("timestamp")
                or not vlan.HasField("operation") or vlan.operation not in (1,2,3)):
            return "identity_or_operation_unqualified",None
        stamp=vlan.timestamp.ToDatetime(tzinfo=timezone.utc)
        return "decoded",{"event_id":event.id,"tenant":vlan.tenant_id,"serial":vlan.serial_number,
            "vlan":str(vlan.id),"operation":vlan.operation,"timestamp":stamp,
            "igmp":vlan.is_igmp_enabled if vlan.HasField("is_igmp_enabled") else None}
    except (DecodeError,ValueError,OverflowError):
        return "decode_failed",None

def selected_switches(bundle):
    from .central_tool import PERSONAS,health_serial,parse_reference_ids
    from .destination_review import DestinationEvidence
    evidence=DestinationEvidence(bundle)
    candidates=[]
    for persona,entry in sorted(bundle["results"].items()):
        if persona not in PERSONAS:continue
        for scope in entry["scopes"]:
            if scope["kind"]!="device":continue
            sid=str(scope["id"])
            serial=health_serial(scope.get("metadata"))
            if not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",serial):continue
            if len(evidence.scopes[persona,sid])!=1:continue
            view=evidence.view(persona,sid,"layer2-vlan")
            if view.get("status")!="list_parsed":continue
            ids={vid for vid in view.get("profiles",{}) if parse_reference_ids(vid)=={vid}
                 and evidence.target(persona,sid,"layer2-vlan",vid)["state"]=="definition_observed"}
            if ids:candidates.append((persona,sid,serial,scope.get("name") or sid,ids))
    # Do not let a duplicated serial select a capture context arbitrarily.
    counts=Counter(c[2] for c in candidates)
    return [c for c in candidates if counts[c[2]]==1]

class StreamReview:
    def __init__(self,serial,ids,started):
        self.serial=serial;self.ids=set(ids);self.started=started
        self.counts=Counter();self.tenants=set();self.latest={};self.seen=set()
    def observe(self,frame,now):
        state,row=decode_vlan_event(frame)
        self.counts["frames"]+=1
        self.counts[state]+=1
        if row is None:return
        if row["serial"]!=self.serial or row["vlan"] not in self.ids:
            self.counts["outside_selected_context"]+=1;return
        if row["timestamp"].timestamp()<self.started.timestamp()-300 or row["timestamp"].timestamp()>now.timestamp()+30:
            self.counts["timestamp_outside_window"]+=1;return
        self.tenants.add(row["tenant"])
        event=(row["tenant"],row["event_id"])
        if event in self.seen:
            self.counts["duplicate_event"]+=1;return
        self.seen.add(event)
        state="deleted" if row["operation"]==2 else "igmp_enabled" if row["igmp"] is True else "igmp_disabled" if row["igmp"] is False else "igmp_not_returned"
        self.counts["selected_events"]+=1
        prev=self.latest.get(row["vlan"])
        if prev is None or row["timestamp"]>prev[0]:self.latest[row["vlan"]]=(row["timestamp"],{state})
        elif row["timestamp"]==prev[0]:prev[1].add(state)
    def report(self,connection,stop):
        conflict=len(self.tenants)>1
        values=Counter()
        for stamp,states in self.latest.values():
            values["tenant_identity_conflict" if conflict else next(iter(states)) if len(states)==1 else "same_timestamp_conflict"]+=1
        return {"schema":1,"kind":"anonymous_switch_vlan_stream_qualification",
                "connection":connection,"stop":stop,"counts":dict(self.counts),
                "selected_vlan_observations":len(self.ids),"vlans_with_events":len(self.latest),
                "latest_event_states":dict(values),"tenant_identity_observed":len(self.tenants)==1,
                "tenant_identity_conflict":conflict,"complete_vlan_state_verified":False,
                "authoritative_capture_tenant_binding_verified":False,"mld_state_verified":False,
                "central_mutations":0,"safe_to_apply":False}

def capture_stream(client,review,*,seconds=60,max_events=2000,connector=None):
    if type(seconds) is not int or not 1<=seconds<=120 or type(max_events) is not int or not 1<=max_events<=5000:
        raise ValueError("Invalid stream bounds")
    if connector is None:
        from websockets.sync.client import connect
        connector=connect
    from .central_tool import EU_REGIONS
    if client.base not in EU_REGIONS:raise ValueError("Unsupported stream region")
    uri="wss://"+urlsplit(client.base).hostname+"/network-monitoring/v1/switch-events?"+urlencode({"event-types":EVENT})
    # Explicit unique mirror subscriber; never compete with the default subscriber.
    headers={"Authorization":"Bearer "+client._token(),"Subscriber-Id":str(uuid4())}
    try:
        with connector(uri,additional_headers=headers,proxy=None,open_timeout=10,close_timeout=2,max_size=1024*1024,max_queue=8,compression=None) as conn:
            deadline=time.monotonic()+seconds
            while review.counts["frames"]<max_events:
                remaining=deadline-time.monotonic()
                if remaining<=0:return review.report("connected","time_limit")
                try:frame=conn.recv(timeout=remaining)
                except TimeoutError:return review.report("connected","time_limit")
                review.observe(frame,datetime.now(timezone.utc))
            return review.report("connected","frame_limit")
    except Exception as exc:
        # Never serialize a handshake, URL, token or server response.
        status=getattr(getattr(exc,"response",None),"status_code",None)
        state="http_"+str(status) if status in (400,401,403,404,429,503) else "connection_or_stream_failed"
        return review.report(state,"connection_ended")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",required=True,type=Path)
    parser.add_argument("--snapshot")
    parser.add_argument("--inventory-only",action="store_true",help="Report captured subscription tiers without authentication or streaming")
    parser.add_argument("--seconds",type=int,choices=range(1,121),default=60)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new report filename")
    client=None
    try:
        from .central_tool import Central,write_private
        from .config_app import Workspace,audit_files
        from .review_dispositions import snapshot_binding
        from .subscription_evidence import tier_index,stream_eligibility,TIER_LABELS
        files=audit_files(args.directory)
        if not files:raise ValueError("No saved capture")
        name=args.snapshot or files[0].name
        workspace=Workspace(args.directory)
        bundle=workspace.reviewed_snapshot(name)
        binding=snapshot_binding(workspace,name,bundle)
        choices=selected_switches(bundle)
        eligibility=stream_eligibility(bundle,choices)
        if args.inventory_only:
            if snapshot_binding(workspace,name,bundle)!=binding:raise ValueError("Capture changed")
            write_private(args.output,eligibility)
            print("Captured switch subscription evidence:",eligibility["tier_observations"])
            return 0
        if not choices:raise ValueError("No qualified switch")
        tiers=tier_index(bundle)
        for i,(persona,sid,serial,label,ids) in enumerate(choices,1):
            tier=tiers.get(serial,"inventory_missing")
            print(f"{i}. {label} ({persona}, {len(ids)} observed VLANs, {TIER_LABELS[tier]})")
        selected=int(input("Choose captured switch number: "))
        if not 1<=selected<=len(choices):raise ValueError("Invalid switch")
        _,__,serial,___,ids=choices[selected-1]
        tier=tiers.get(serial,"inventory_missing")
        if tier=="foundation":
            # A saved tier may be stale; request an updated capture, not a repeated denied subscription.
            if snapshot_binding(workspace,name,bundle)!=binding:raise ValueError("Capture changed")
            write_private(args.output,{**eligibility,"connection":"not_attempted","stop":"captured_foundation_tier",
                                      "selected_tier":tier})
            print("Captured Foundation tier; streaming not attempted. Refresh inventory if licensing changed.")
            return 1
        from websockets.sync.client import connect
        message_types()
        token=os.getenv("CENTRAL_ACCESS_TOKEN")
        cid=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client=Central(bundle["region"],token,cid,secret)
        review=StreamReview(serial,ids,datetime.now(timezone.utc))
        report=capture_stream(client,review,seconds=args.seconds,connector=connect)
        report["selected_tier"]=tier
        if snapshot_binding(workspace,name,bundle)!=binding:raise ValueError("Capture changed")
        write_private(args.output,report)
        print("Anonymous switch VLAN stream evidence:",report["connection"],report["stop"])
        return 0 if report["connection"]=="connected" else 1
    except ImportError:
        parser.exit(1,"Install optional stream dependencies: python -m pip install protobuf websockets==15.0.1\n")
    except (ValueError,KeyError,TypeError,OSError,RuntimeError,EOFError):
        parser.exit(1,"Stream qualification blocked; verify saved capture, connection and optional dependencies.\n")
    finally:
        if client is not None:client.token=client.client_id=client.client_secret=None

if __name__=="__main__":raise SystemExit(main())
