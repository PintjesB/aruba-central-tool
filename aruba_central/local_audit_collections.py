"""Save portable audit definitions privately, separate from captured results."""
import json,os,re,uuid
from pathlib import Path
from .audit_rule_collections import validate_collection

ID=re.compile(r"[0-9a-f]{32}")
def path_for(directory,identity):
    if not isinstance(identity,str) or not ID.fullmatch(identity):raise ValueError("Unknown audit collection")
    return Path(directory)/("audit-rule-collection-"+identity+".json")

def save_collection(directory,document):
    validate_collection(document)
    payload=json.dumps(document,ensure_ascii=False,allow_nan=False)
    if len(payload.encode("utf-8"))>16000:raise ValueError("Rule collection too large")
    identity=uuid.uuid4().hex
    path=path_for(directory,identity)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True);raise
    return identity

def read_collection(directory,identity):
    path=path_for(directory,identity)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16000:raise ValueError("Unknown audit collection")
    return validate_collection(json.loads(path.read_text(encoding="utf-8")))

def list_collections(directory):
    rows=[]
    for path in Path(directory).glob("audit-rule-collection-*.json"):
        identity=path.stem.removeprefix("audit-rule-collection-")
        try:
            document=read_collection(directory,identity)
            rows.append({"id":identity,"name":document["name"],"rules":len(document["rules"])})
        except (ValueError,TypeError,KeyError,OSError):continue
    return sorted(rows,key=lambda row:(row["name"].casefold(),row["id"]))

def delete_collection(directory,identity):
    path=path_for(directory,identity)
    read_collection(directory,identity)
    path.unlink()
