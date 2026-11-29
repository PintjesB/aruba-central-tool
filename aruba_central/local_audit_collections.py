"""Private local library for validated declarative audit rules."""
import json,os,re,uuid
from pathlib import Path
from .audit_rule_collections import validate_collection

ID=re.compile(r"[0-9a-f]{32}")
def collection_path(directory,identity):
    if not isinstance(identity,str) or not ID.fullmatch(identity):
        raise ValueError("Unknown rule collection")
    return Path(directory)/("audit-rules-"+identity+".json")

def save_collection(directory,document):
    validate_collection(document)
    encoded=json.dumps(document,ensure_ascii=False,allow_nan=False)
    if len(encoded.encode("utf-8"))>16000:raise ValueError("Rule collection too large")
    identity=uuid.uuid4().hex
    path=collection_path(directory,identity)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return identity

def read_collection(directory,identity):
    path=collection_path(directory,identity)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16000:
        raise ValueError("Unknown rule collection")
    return validate_collection(json.loads(path.read_text(encoding="utf-8")))

def list_collections(directory):
    rows=[]
    for path in Path(directory).glob("audit-rules-*.json"):
        identity=path.stem.removeprefix("audit-rules-")
        try:
            document=read_collection(directory,identity)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            continue
        rows.append({"id":identity,"name":document["name"],"rules":len(document["rules"])})
    return sorted(rows,key=lambda r:(r["name"].casefold(),r["id"]))

def delete_collection(directory,identity):
    path=collection_path(directory,identity)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unknown rule collection")
    path.unlink()
