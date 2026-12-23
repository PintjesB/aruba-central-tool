"""Standalone, offline configuration review dashboard."""
import json
from collections import Counter, defaultdict
from html import escape

from .workspace_ui import module_label, persona_label


COLUMNS = ("Device function", "Profile type", "Scope type", "Device or scope", "Profile", "Finding",
           "Different settings", "Same profile on")

LABELS = {
    "local_differs_from_global": "Differs from Global",
    "local_matches_global": "Matches Global",
    "local_without_global_match": "Local only",
    "device_local_profile": "Device local",
    "global_local_profile": "Global local",
    "global_reference_unverified": "Global reference unknown",
    "local_effective_mismatch": "Local/effective mismatch",
    "source_conflict": "Source conflict",
    "effective_source_unverified": "Source unknown",
    "effective_only_unverified": "Effective only",
    "scope_unqualified": "Scope unqualified",
    "no_profiles_observed": "No profiles observed",
    "inherited": "Inherited",
    "shared": "Library assigned",
    "default_profile": "Default",
}

LOCAL = {"local_differs_from_global", "local_matches_global", "local_without_global_match",
         "device_local_profile", "global_local_profile", "global_reference_unverified",
         "local_effective_mismatch"}
REVIEW = {"scope_unqualified", "effective_only_unverified", "source_conflict",
          "effective_source_unverified", "global_reference_unverified",
          "local_effective_mismatch", "local_differs_from_global", "local_without_global_match"}


def e(value):
    return escape(str(value), quote=True)


def dump(value):
    return e(json.dumps(value, indent=2, ensure_ascii=False))


def option_list(values, labels=None):
    return '<option value="">All</option>' + "".join(
        f'<option value="{e(v)}">{e((labels or {}).get(v, v))}</option>'
        for v in sorted(set(values)))


def difference_table(fields):
    if fields is None:
        return '<p class="muted">No verified comparison reference.</p>'
    if not fields:
        return '<p class="muted">Exact captured bodies match.</p>'
    def value(d, key):
        return f'<code>{dump(d[key])}</code>' if key in d else '<em class="muted">Absent</em>'
    rows = []
    for d in fields:
        path = ".".join(map(str, d["path"])) or "(root)"
        rows.append(f'<tr><td>{e(path)}</td><td>{value(d, "reference_value")}</td>'
                    f'<td>{value(d, "local_value")}</td><td>{e(d["kind"].replace("_", " "))}</td></tr>')
    return ('<div class="diff-wrap"><table class="diff"><thead><tr><th>Setting</th><th>Global reference</th>'
            '<th>Local value</th><th>Difference</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')


INFRASTRUCTURE = {"ethernet-interfaces", "vlan-interfaces", "portchannels"}
COMPARISON = {"local_differs_from_global", "local_matches_global", "local_without_global_match",
              "global_reference_unverified"}


def finding_category(module, scope, row):
    if row.get("local") is None or row["status"] == "default_profile":
        return "other"
    if scope["scope_kind"] == "global":
        return "global"
    if module in INFRASTRUCTURE or row["status"] == "device_local_profile":
        return "infrastructure"
    if row["status"] in COMPARISON:
        return "candidate"
    return "unclassified_local"


def repeated_key(persona, module, row):
    return (persona, module, row["identity"],
            json.dumps(row["local"], sort_keys=True, separators=(",", ":"), allow_nan=False))


def repeated_local_profiles(records):
    """Group exact reusable local bodies across distinct scopes, never ports."""
    groups = defaultdict(dict)
    for persona, module, name, scope in records:
        if not scope["review"]["qualified"]:
            continue
        for row in scope["review"]["profiles"]:
            if finding_category(module, scope, row) == "candidate":
                groups[repeated_key(persona, module, row)][scope["scope"]] = (
                    scope["scope_kind"], name, row["status"])
    return {key: members for key, members in groups.items() if len(members) > 1}


def render_dashboard(bundle, records, shape):
    rows = []
    counts = Counter()
    categories = Counter()
    repeated = repeated_local_profiles(records)
    repeated_ids = {key: index for index, key in enumerate(sorted(repeated), 1)}
    qualified = sum(scope["review"]["qualified"] for _, _, _, scope in records)
    for persona, module, name, scope in records:
        review = scope["review"]
        profiles = review["profiles"]
        if not review["qualified"] or not profiles:
            profiles = [{"identity": "", "status": "scope_unqualified" if not review["qualified"]
                         else "no_profiles_observed", "local": None, "effective": None,
                         "global_reference": None, "global_differences": None, "annotations": {}}]
            if not review["qualified"] and scope["effective_view"].get("status") == "list_parsed":
                for key, raw in scope["effective_view"].get("profiles", {}).items():
                    profiles.append({"identity": key, "status": "effective_only_unverified",
                                     "local": None, "effective": {k: v for k, v in raw.items() if k != "@"},
                                     "global_reference": None, "global_differences": None,
                                     "annotations": raw.get("@", {})})
        for row in profiles:
            status = row["status"]
            counts[status] += 1
            category = finding_category(module, scope, row)
            categories[category] += 1
            repeated_id = ""
            members = {}
            if category == "candidate":
                key = repeated_key(persona, module, row)
                members = repeated.get(key, {})
                repeated_id = repeated_ids.get(key, "")
            fields = row.get("global_differences")
            diff_count = "Not comparable" if fields is None else str(len(fields))
            body = {k: row[k] for k in ("local", "effective", "global_reference",
                                        "global_differences", "annotations")}
            if status == "scope_unqualified":
                body = {"local_shape": shape(scope["local_view"]),
                        "effective_shape": shape(scope["effective_view"]),
                        "local_status": review["local_status"], "effective_status": review["effective_status"]}
            tone = ("warning" if status in REVIEW else "positive" if status in
                    {"inherited", "shared", "local_matches_global"} else "neutral")
            attrs = {"persona": persona, "module": module, "scope": scope["scope_kind"],
                     "name": name, "status": status,
                     "local": "yes" if row.get("local") is not None and status != "default_profile" else "no",
                     "category": category, "repeated": str(repeated_id),
                     "qualified": "yes" if review["qualified"] else "no",
                     "review": "yes" if status in REVIEW else "no"}
            attributes = " ".join(f'data-{k}="{e(v)}"' for k, v in attrs.items())
            # Show names an engineer reads; exports and search keep the API codes.
            cells = ((persona_label(persona), persona), (module_label(module), module),
                     (scope["scope_kind"].capitalize(), scope["scope_kind"]), (name, None), (row["identity"] or "Not named", row["identity"] or "—"))
            cells_html = "".join(f'<td data-label="{label}"' + (f' data-code="{e(code)}"' if code is not None else "") + f'>{e(text)}</td>'
                                 for label, (text, code) in zip(COLUMNS, cells))
            details = (difference_table(fields) +
                       '<div class="evidence-grid">' +
                       "".join(f'<section><h4>{label}</h4><pre>{dump(body.get(key))}</pre></section>'
                               for key, label in (("local", "Local"), ("effective", "Effective"),
                                                  ("global_reference", "Global reference")))
                       + '</div>' if status != "scope_unqualified" else
                       '<p class="muted">These views are not sufficiently validated to classify the scope.</p>')
            if members:
                details += '<h4>Identical local profile across scopes</h4><p class="muted">Exact captured body and identity match; inheritance and migration safety are not established.</p><ul>' + "".join(
                    f"<li>{e(kind)} / {e(member)} ({e(LABELS.get(member_status, member_status))})</li>"
                    for _, (kind, member, member_status) in sorted(members.items())) + "</ul>"
            rows.append(f'<tr class="finding" {attributes}>' + cells_html +
                        f'<td data-label="Finding"><span class="status {tone}">{e(LABELS.get(status, status))}</span></td>'
                        f'<td class="numeric" data-label="Different settings">{e(diff_count)}</td>'
                        f'<td class="numeric" data-label="Same profile on" data-code="{len(members) if members else "—"}">{str(len(members)) + " scopes" if members else "This scope only"}</td>'
                        f'<td><button class="inspect" type="button">Inspect</button>'
                        f'<template><div class="detail-title"><h2>{e(module_label(module))} {e(row["identity"] or name)}</h2>'
                        f'<p>{e(LABELS.get(status, status))} on {e(name)}, {e(persona_label(persona))}</p></div>'
                        + details + f'<details><summary>Raw evidence and source annotations</summary><pre>{dump(body)}</pre></details>'
                        '</template></td></tr>')
    selectors = [
        ("persona", "Device function", [p for p, _, _, _ in records], {p: persona_label(p) for p, _, _, _ in records}),
        ("module", "Profile type", [m for _, m, _, _ in records], {m: module_label(m) for _, m, _, _ in records}),
        ("scope", "Scope type", [s["scope_kind"] for _, _, _, s in records], {s["scope_kind"]: s["scope_kind"].capitalize() for _, _, _, s in records}),
        ("name", "Device or scope", [n for _, _, n, _ in records], None),
        ("status", "Finding", list(counts), LABELS),
    ]
    filters = "".join(f'<label>{label}<select id="{key}">{option_list(values, labels)}</select></label>'
                      for key, label, values, labels in selectors)
    views = [
        ("candidate", "Can be consolidated", categories["candidate"]),
        ("repeated", "Repeated profiles", len(repeated)),
        ("different", "Differs from Global", counts["local_differs_from_global"]),
        ("infrastructure", "Ports and interfaces", categories["infrastructure"]),
        ("local", "All local settings", sum(categories[k] for k in ("candidate", "infrastructure", "global", "unclassified_local"))),
        ("review", "Needs review", sum(counts[s] for s in REVIEW)),
        ("unqualified", "Could not be read", counts["scope_unqualified"]),
        ("all", "Everything", None),
    ]
    tabs = "".join(f'<button type="button" data-quick="{k}" aria-pressed="{str(k == "candidate").lower()}">{e(title)}'
                   + (f' <span>{number}</span>' if number is not None else "") + '</button>' for k, title, number in views)
    return HEAD + (
        f'<p class="captured">Captured {e(bundle.get("captured_at", "at an unknown time"))}. Qualified module scopes: {qualified}/{len(records)}</p>'
        '<section class="workspace" aria-label="Captured profiles">'
        '<div class="quick" role="group" aria-label="Show">' + tabs + '</div>'
        '<div class="filters">' + filters +
        '<label class="search">Search<input id="query" type="search" placeholder="Device, profile or setting"></label>'
        '<button id="reset" class="quiet">Reset</button></div>'
        '<div class="table-bar"><span id="count" aria-live="polite"></span><label class="check"><input id="grouped" type="checkbox"> Group identical profiles</label><label class="check"><input id="diagnostics" type="checkbox"> Include incomplete reads</label><label class="check">Rows per page '
        '<select id="page-size"><option>25</option><option selected>50</option><option>100</option></select></label><button id="export">Export CSV</button></div>'
        '<div class="table-wrap"><table id="findings"><thead><tr>' +
        "".join(f'<th><button data-sort="{i}">{label}</button></th>'
                for i, label in enumerate(COLUMNS)) +
        '<th><span class="sr-only">Details</span></th></tr></thead><tbody>' + "".join(rows) +
        '</tbody></table><p id="empty" hidden>Nothing matches these filters. Reset them or pick another view.</p></div>'
        '<div class="pager"><button id="prev">Previous</button><span id="page"></span><button id="next">Next</button></div></section>'
        + TAIL)


HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Full configuration report</title><style>
:root{color-scheme:light;--bg:#f1f3f6;--surface:#fff;--text:#1c2430;--muted:#566171;--line:#d9dee5;--control:#7c8797;--accent:#8a2768;--primary:#8a2768;--soft:#f8edf4;--green:#1c6b40;--green-bg:#e4f3ea;--warn:#855310;--warn-bg:#fcf0d8;--label:Bahnschrift,"DIN Alternate","Segoe UI Variable Display","Segoe UI",Inter,system-ui,sans-serif}
:root[data-theme=dark]{color-scheme:dark;--bg:#1a1e25;--surface:#22272f;--text:#e9ecf1;--muted:#a9b2bf;--line:#39414d;--control:#7f8a9a;--accent:#f0a3cf;--primary:#a5387d;--soft:#3a2b38;--green:#8bdcab;--green-bg:#203a2c;--warn:#f0c67c;--warn-bg:#43361f}
*{box-sizing:border-box}body{margin:0;background:var(--surface);color:var(--text);font:14px/1.5 "Segoe UI Variable Text","Segoe UI",Inter,system-ui,-apple-system,sans-serif}
header{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:10px 28px;border-bottom:1px solid var(--line)}.brand{display:flex;align-items:center;gap:10px}
.brand i{width:8px;height:26px;border-radius:2px;background:var(--primary)}.brand strong{font:600 19px/1.1 var(--label);display:block}.brand small{color:var(--muted);font-size:12px}
main{max-width:1680px;margin:auto;padding:20px 28px 40px}main>p:first-child{margin:0 0 6px}a{color:var(--accent);font-weight:600;text-underline-offset:3px}h1{font:600 28px/1.2 var(--label);margin:0 0 6px}.lead{color:var(--muted);margin:0 0 6px;max-width:80ch}
.captured,.muted{color:var(--muted);margin:0 0 14px}.captured{font-size:12px}h2{margin:0 0 4px;font:600 20px/1.25 var(--label)}h4{margin:0 0 6px;font-size:13px}
button,select,input{font:inherit;font-size:13px;color:var(--text)}button{min-height:36px;background:transparent;border:1px solid var(--line);border-radius:5px;padding:7px 12px;font-weight:600;cursor:pointer}button:hover{border-color:var(--accent);color:var(--accent)}
button.quiet{border-color:transparent;color:var(--muted)}:is(a,button,select,input,summary):focus-visible{outline:2px solid var(--accent);outline-offset:2px}button:disabled{opacity:.45;cursor:default}
.quick{display:flex;flex-wrap:wrap;gap:0 18px;border-block:1px solid var(--line);margin-bottom:14px}.quick button{border:0;border-bottom:2px solid transparent;border-radius:0;padding:9px 0;color:var(--muted)}.quick button:hover{color:var(--accent)}
.quick button.selected{border-bottom-color:var(--accent);color:var(--text)}.quick span{font-variant-numeric:tabular-nums;font-weight:400;color:var(--muted);margin-left:3px}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin-bottom:12px}label{display:grid;gap:5px;font-size:12px;font-weight:600;color:var(--muted);min-width:0}.filters label{flex:1 1 150px}
select,input:not([type=checkbox]){min-height:36px;padding:7px 10px;border:1px solid var(--control);border-radius:5px;background:var(--surface);min-width:0;width:100%}
select{appearance:none;padding-right:28px;background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);background-position:calc(100% - 15px) 50%,calc(100% - 10px) 50%;background-size:5px 5px;background-repeat:no-repeat}
input[type=checkbox]{accent-color:var(--primary);width:16px;height:16px;margin:0}.filters .search{flex:2 1 220px}
.table-bar,.pager{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;margin-bottom:12px}.table-bar #count{margin-right:auto;color:var(--muted)}.check{display:flex;align-items:center;gap:7px;color:var(--text);font-weight:500}.check select{width:auto}.pager{margin:12px 0 0;justify-content:center}
.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:6px}table{width:100%;border-collapse:collapse;text-align:left}th{background:var(--bg);color:var(--muted);white-space:nowrap;font-size:12px}
th,td{padding:10px 14px;border-bottom:1px solid var(--line);vertical-align:middle}tbody tr:last-child td{border-bottom:0}th button{min-height:0;padding:0;border:0;color:inherit;font-size:12px}th[aria-sort] button{color:var(--text)}th[aria-sort=ascending] button::after{content:" \\2191"}th[aria-sort=descending] button::after{content:" \\2193"}
tr.finding:hover{background:var(--soft)}td{overflow-wrap:anywhere}td:nth-child(5){font-weight:600}.numeric{font-variant-numeric:tabular-nums}.status{display:inline-block;font-size:12px;font-weight:600;padding:3px 8px;border-radius:3px}
.positive{background:var(--green-bg);color:var(--green)}.warning{background:var(--warn-bg);color:var(--warn)}.neutral{background:var(--bg);color:var(--muted)}
.inspect{color:var(--accent);min-height:32px;padding:4px 10px}[hidden]{display:none!important}#empty{padding:20px;margin:0;color:var(--muted)}.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
dialog{background:var(--surface);color:var(--text);border:1px solid var(--line);border-radius:10px;width:min(1100px,94vw);max-height:90vh;padding:0 24px 24px}dialog::backdrop{background:#1c243080}
.dialog-head{display:flex;justify-content:flex-end;position:sticky;top:0;z-index:1;background:var(--surface);padding:14px 0 6px}.detail-title p{color:var(--muted);margin:0 0 16px}
.evidence-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:16px 0}
pre,code{font:12px/1.5 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}pre{background:var(--bg);padding:12px;border-radius:5px;max-height:400px;overflow:auto;margin:0}
.diff-wrap{overflow:auto}summary{cursor:pointer;margin:12px 0;color:var(--accent);font-weight:600}
@media(max-width:760px){header{padding:10px 16px}main{padding:16px 16px 32px}h1{font-size:23px}.filters label{flex-basis:calc(50% - 6px)}.filters .search{flex-basis:100%}.table-bar #count{flex-basis:100%}.evidence-grid{grid-template-columns:1fr}
#findings thead{display:none}.table-wrap{border:0;overflow:visible}#findings,#findings tbody{display:block}#findings tr{display:grid;grid-template-columns:1fr 1fr;gap:8px 14px;border:1px solid var(--line);border-radius:6px;padding:12px;margin-bottom:10px}#findings td{border:0;padding:0;min-width:0}#findings td[data-label]::before{content:attr(data-label);display:block;color:var(--muted);font-size:12px;font-weight:400}#findings td:last-child{grid-column:1/-1}}
</style></head><body><header><div class="brand"><i aria-hidden="true"></i><div><strong>Central</strong><small>Configuration toolbox</small></div></div><button id="theme" type="button">Dark mode</button></header><main>
<h1>Full configuration report</h1><p class="lead">Browse every captured profile and see how it compares with Global. This file works offline and changes nothing in Central.</p>
<p class="lead">A match with Global does not prove a local copy is safe to remove. This report contains private data, so share it with care.</p>
"""


TAIL = r"""</main><dialog id="detail"><div class="dialog-head"><button id="close">Close</button></div><div id="detail-body"></div></dialog>
<script>
'use strict';
const $=id=>document.getElementById(id);
const table=$('findings'), tbody=table.tBodies[0];
const rows=Array.from(tbody.querySelectorAll('.finding'));
const keys=['persona','module','scope','name','status'];
const searchable=new Map(rows.map(row=>[row,(Array.from(row.cells).slice(0,7).map(c=>c.textContent+' '+(c.dataset.code||'')).join(' ')+' '+row.querySelector('template').content.textContent).toLowerCase()]));
let quick='candidate', page=0, sort=0, ascending=true, filtered=[];
const collator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
function matchQuick(r){
  if(quick==='local')return r.dataset.local==='yes';
  if(quick==='candidate')return r.dataset.category==='candidate';
  if(quick==='infrastructure')return r.dataset.category==='infrastructure';
  if(quick==='repeated')return Boolean(r.dataset.repeated);
  if(quick==='review')return r.dataset.review==='yes';
  if(quick==='different')return r.dataset.status==='local_differs_from_global';
  if(quick==='unqualified')return r.dataset.status==='scope_unqualified';
  return true;
}
function update(reset=false){
  if(reset)page=0;
  const q=$('query').value.trim().toLowerCase();
  filtered=rows.filter(r=>($('diagnostics').checked||r.dataset.qualified==='yes')&&matchQuick(r)&&keys.every(k=>!$(k).value||r.dataset[k]===$(k).value)&&searchable.get(r).includes(q));
  filtered.sort((a,b)=>(ascending?1:-1)*collator.compare(a.cells[sort].dataset.code??a.cells[sort].textContent,b.cells[sort].dataset.code??b.cells[sort].textContent));
  // Preserve all matching instances for filtering and export.
  const seen=new Set();
  const display=$('grouped').checked?filtered.filter(r=>{
    if(!r.dataset.repeated)return true;
    const k=r.dataset.repeated+'|'+r.dataset.status;
    if(seen.has(k))return false;
    seen.add(k);return true;
  }):filtered;
  const size=Number($('page-size').value), pages=Math.max(1,Math.ceil(display.length/size));
  page=Math.max(0,Math.min(page,pages-1));
  const visible=display.slice(page*size,(page+1)*size);
  for(const r of rows)r.hidden=true;
  for(const r of visible){r.hidden=false;tbody.appendChild(r);}
  $('count').textContent=display.length.toLocaleString()+(display.length===1?' profile':' profiles')+(display.length!==filtered.length?' grouped from '+filtered.length.toLocaleString():'');
  $('page').textContent='Page '+(page+1)+' of '+pages;
  $('prev').disabled=page===0;$('next').disabled=page>=pages-1;
  $('empty').hidden=display.length!==0;
  for(const b of document.querySelectorAll('[data-quick]')){b.classList.toggle('selected',b.dataset.quick===quick);b.setAttribute('aria-pressed',String(b.dataset.quick===quick));}
  for(const b of table.querySelectorAll('[data-sort]')){
    b.parentElement.removeAttribute('aria-sort');
    if(Number(b.dataset.sort)===sort)b.parentElement.setAttribute('aria-sort',ascending?'ascending':'descending');
  }
}
for(const b of document.querySelectorAll('[data-quick]'))b.addEventListener('click',()=>{quick=b.dataset.quick;$('diagnostics').checked=quick==='unqualified'||quick==='review';update(true);});
for(const k of keys)$(k).addEventListener('change',()=>update(true));
$('query').addEventListener('input',()=>update(true));
$('page-size').addEventListener('change',()=>update(true));
$('grouped').addEventListener('change',()=>update(true));
$('diagnostics').addEventListener('change',()=>update(true));
$('reset').addEventListener('click',()=>{for(const k of keys)$(k).value='';$('query').value='';$('grouped').checked=false;$('diagnostics').checked=false;quick='candidate';update(true);});
$('prev').addEventListener('click',()=>{page--;update();});
$('next').addEventListener('click',()=>{page++;update();});
for(const b of table.querySelectorAll('[data-sort]'))b.addEventListener('click',()=>{
  const n=Number(b.dataset.sort);ascending=n===sort?!ascending:true;sort=n;update(true);
});
tbody.addEventListener('click',event=>{
  const b=event.target.closest('.inspect');if(!b)return;
  $('detail-body').replaceChildren(b.parentElement.querySelector('template').content.cloneNode(true));
  $('detail').showModal();
});
$('close').addEventListener('click',()=>$('detail').close());
const setTheme=dark=>{document.documentElement.dataset.theme=dark?'dark':'light';$('theme').textContent=dark?'Light mode':'Dark mode';};
setTheme(matchMedia('(prefers-color-scheme: dark)').matches);
$('theme').addEventListener('click',()=>{
  const dark=document.documentElement.dataset.theme!=='dark';
  document.documentElement.dataset.theme=dark?'dark':'light';$('theme').textContent=dark?'Light mode':'Dark mode';
});
function csvCell(value){
  let s=String(value);
  if(/^[\s]*[=+\-@]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;
  return '"'+s.replace(/"/g,'""')+'"';
}
$('export').addEventListener('click',()=>{
  const header=['Function','Module','Scope type','Scope','Profile','Finding','Global differences','Matching scopes'];
  const csv=[header,...filtered.map(row=>Array.from(row.cells).slice(0,8).map(c=>c.dataset.code??c.textContent))].map(r=>r.map(csvCell).join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='central-config-summary.csv';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});
update();
</script></body></html>"""
