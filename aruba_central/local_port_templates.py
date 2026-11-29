"""Private reusable literal port field templates; never deployment objects."""
import json,os,re,uuid
from pathlib import Path
from .advanced_review import PORT_FIELDS

def validate_template(document):
    if not isinstance(document,dict) or set(document)!={"schema","kind","name","fields"} or type(document["schema"]) is not int or document["schema"]!=1 or document["kind"]!="literal_port_template":
        raise ValueError("Invalid port template")
    name=document["name"]
    fields=document["fields"]
    if not isinstance(name,str) or not name.strip() or len(name)>100 or any(ord(c)<32 for c in name):
        raise ValueError("Invalid template name")
    if not isinstance(fields,dict) or not fields or set(fields)-(PORT_FIELDS-{"routing"}):
        raise ValueError("Unsupported template fields")
    payload=json.dumps(fields,ensure_ascii=False,allow_nan=False)
    if len(payload.encode("utf-8"))>4096:raise ValueError("Template too large")
    return document

def path_for(directory,identity):
    if not isinstance(identity,str) or not re.fullmatch(r"[0-9a-f]{32}",identity):
        raise ValueError("Unknown port template")
    return Path(directory)/("port-template-"+identity+".json")

def save_template(directory,document):
    validate_template(document)
    identity=uuid.uuid4().hex
    path=path_for(directory,identity)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            json.dump(document,stream,ensure_ascii=False,allow_nan=False)
            stream.flush();os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True);raise
    return identity

def read_template(directory,identity):
    path=path_for(directory,identity)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>8192:raise ValueError("Unknown port template")
    return validate_template(json.loads(path.read_text(encoding="utf-8")))

def list_templates(directory):
    rows=[]
    for path in Path(directory).glob("port-template-*.json"):
        identity=path.stem.removeprefix("port-template-")
        try:
            doc=read_template(directory,identity)
            rows.append({"id":identity,"name":doc["name"],"fields":len(doc["fields"])})
        except (ValueError,TypeError,OSError,KeyError):continue
    return sorted(rows,key=lambda row:(row["name"].casefold(),row["id"]))

def delete_template(directory,identity):
    read_template(directory,identity)
    path_for(directory,identity).unlink()
