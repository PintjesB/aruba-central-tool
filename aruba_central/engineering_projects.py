"""Private snapshot-bound engineering project records, never deployment jobs."""
import json,os,re,uuid
from pathlib import Path
from .review_manifest import validate_selection

ID=re.compile(r"[0-9a-f]{32}")
def project_path(directory,identity):
    if not isinstance(identity,str) or not ID.fullmatch(identity):raise ValueError("Unknown project")
    return Path(directory)/("engineering-project-"+identity+".json")

def validate_metadata(name,note):
    if not isinstance(name,str) or not name.strip() or len(name)>100 or any(ord(c)<32 for c in name):raise ValueError("Invalid project name")
    if not isinstance(note,str) or len(note)>2000 or any(ord(c)<32 and c not in "\r\n\t" for c in note):raise ValueError("Invalid project notes")

def validate_manifest_size(manifest):
    if not isinstance(manifest,dict):raise ValueError("Invalid selection")
    try:payload=json.dumps(manifest,ensure_ascii=False,allow_nan=False).encode("utf-8")
    except (TypeError,ValueError):raise ValueError("Invalid selection JSON") from None
    if len(payload)>14000:raise ValueError("Oversized selection")


def create_project(workspace,name,note,manifest,*,parent=""):
    validate_metadata(name,note)
    validate_manifest_size(manifest)
    if parent:
        project_path(workspace.directory,parent)
        original=next((r for r in list_projects(workspace.directory) if r["id"]==parent),None)
        if original is None:raise ValueError("Unknown parent project")
    validation=validate_selection(workspace,manifest)
    if not validation["review_export_gates_passed"]:raise ValueError("Resolve review export blockers before saving")
    identity=uuid.uuid4().hex
    record={"schema":1,"id":identity,"name":name.strip(),"note":note,"manifest":manifest,"safe_to_apply":False}
    if parent:record["parent"]=parent
    path=project_path(workspace.directory,identity)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            json.dump(record,stream,ensure_ascii=False,allow_nan=False)
            stream.flush();os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True);raise
    return record

def list_projects(directory):
    rows=[]
    for path in sorted(Path(directory).glob("engineering-project-*.json")):
        try:
            identity=path.stem.removeprefix("engineering-project-")
            if path.is_symlink() or project_path(directory,identity)!=path or path.stat().st_size>100000:continue
            data=json.loads(path.read_text(encoding="utf-8"))
            if data.get("schema")!=1 or data.get("id")!=identity or data.get("safe_to_apply") is not False:continue
            validate_metadata(data["name"],data["note"])
            validate_manifest_size(data["manifest"])
            if "parent" in data and (data["parent"]==identity or not isinstance(data["parent"],str) or not ID.fullmatch(data["parent"])):continue
            rows.append(data)
        except (ValueError,OSError,KeyError,TypeError,AttributeError):continue
    return sorted(rows,key=lambda r:(r["name"].casefold(),r["id"]))

def project_review(workspace,record,*,include_plan=False):
    try:
        if include_plan:
            from .review_manifest import selection_with_plan
            result,plan=selection_with_plan(workspace,record["manifest"])
            return {"state":"review_gates_passed" if result["review_export_gates_passed"] else "review_blocked","validation":result,"plan":plan}
        result=validate_selection(workspace,record["manifest"])
        return {"state":"review_gates_passed" if result["review_export_gates_passed"] else "review_blocked","validation":result}
    except (ValueError,KeyError,TypeError,OSError):
        return {"state":"snapshot_or_selection_unverified","validation":None}

def delete_project(directory,identity):
    path=project_path(directory,identity)
    if path.is_symlink() or not path.is_file():raise ValueError("Unknown project")
    path.unlink()


def compare_projects(workspace,baseline,candidate):
    before=project_review(workspace,baseline)
    after=project_review(workspace,candidate)
    a,b=baseline["manifest"],candidate["manifest"]
    same_binding=a.get("snapshot")==b.get("snapshot") and a.get("snapshot_binding")==b.get("snapshot_binding")
    result={"baseline_state":before["state"],"candidate_state":after["state"],"same_snapshot_binding":same_binding,"rows":[],"counts":{},"safe_to_apply":False}
    if before["state"]!="review_gates_passed" or after["state"]!="review_gates_passed":
        result["state"]="selection_unverified";return result
    if not same_binding:
        result["state"]="different_snapshot_bindings";return result
    from collections import Counter
    old={s["id"]:s["destination"] for s in a["selections"]}
    new={s["id"]:s["destination"] for s in b["selections"]}
    for identity in sorted(old.keys()|new.keys()):
        state="added" if identity not in old else "removed" if identity not in new else "destination_changed" if old[identity]!=new[identity] else "unchanged"
        result["rows"].append({"id":identity,"state":state,"before":old.get(identity),"after":new.get(identity)})
    result["counts"]=dict(Counter(row["state"] for row in result["rows"]))
    result["state"]="literal_selection_comparison"
    return result


def revision_lineage(records,identity):
    """Trace saved parent links without trusting lineage as selection evidence."""
    index={r["id"]:r for r in records}
    if identity not in index:raise ValueError("Unknown project")
    chain=[];seen=set();current=identity
    while current:
        if current in seen:return {"state":"cycle","chain":list(reversed(chain))}
        if current not in index:return {"state":"missing_parent","chain":list(reversed(chain))}
        seen.add(current)
        record=index[current]
        chain.append(record)
        current=record.get("parent","")
    return {"state":"complete","chain":list(reversed(chain))}
