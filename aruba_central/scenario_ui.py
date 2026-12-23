"""Compact, result-first presentation shared by placement and scenario reviews."""
from .workspace_ui import e

SCENARIO_CSS = """
main:has(.scenario-controls) > .page-intro{margin-bottom:12px;gap:8px}
main:has(.scenario-controls) > .page-intro h1{margin-bottom:4px}
.app-shell main .scenario-controls{padding:12px 0;margin-bottom:12px;max-width:880px}
.scenario-form{display:grid;grid-template-columns: minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) auto;gap:8px 12px;align-items:end}
.scenario-form > label,.scenario-advanced-fields > label{min-width:0;font-size:12px}
.scenario-form select{width:100%;min-width:0;font-size:13px;font-weight:500}
.scenario-form > button{white-space:nowrap;justify-content:center;justify-self:start}
.scenario-form .scenario-advanced{grid-column:1/-1;min-width:0;margin:0;padding:0;border:0;background:transparent}
.scenario-advanced > summary{margin:0;padding:5px 0;font-size:13px}
.scenario-advanced-fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px 12px;padding:8px 0}
.scenario-advanced-fields .scenario-compare{display:flex;align-items:center;gap:8px;grid-column:1/-1;color:var(--text);font-weight:500}
.scenario-advanced-fields .scenario-compare input{flex:none}
.app-shell main .scenario-results{padding:14px 0;margin-bottom:12px;min-width:0}
.scenario-results > h2{margin-bottom:8px}
.scenario-summary{display:flex;flex-wrap:wrap;gap:4px 16px;margin:0 0 10px;padding:0 0 8px;border-bottom:1px solid var(--line);font-size:13px}
.scenario-summary > div{display:flex;align-items:baseline;gap:5px;min-width:0}
.scenario-summary dt{color:var(--muted);font-weight:500}
.scenario-summary dd{order:-1;margin:0;font-weight:650;font-variant-numeric:tabular-nums}
.scenario-support{margin-top:12px}
.scenario-support > summary{font-size:13px}
@media(max-width:760px){
 .app-shell main .scenario-controls,.app-shell main .scenario-results{padding:10px 0}
 .scenario-form{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 10px}
 .scenario-form > label:first-of-type{grid-column:1/-1}
 .scenario-form > button{grid-column:1/-1;min-height:40px}
 .scenario-form:has(.scenario-advanced) > button{grid-column:2;grid-row:3}
 .scenario-form .scenario-advanced{grid-column:1;grid-row:3;align-self:center}
 .scenario-form:has(.scenario-advanced[open]) .scenario-advanced{grid-column:1/-1}
 .scenario-form:has(.scenario-advanced[open]) > button{grid-column:1/-1;grid-row:4}
 .scenario-advanced-fields{grid-template-columns:repeat(2,minmax(0,1fr))}
 .scenario-form select{min-height:40px}
 .scenario-summary{gap:4px 12px;font-size:12px}
 .scenario-summary > div{flex:1 1 calc(50% - 12px)}
 .scenario-results .data-grid > .table-toolbar:not(.paging){margin-bottom:8px}
}
@media(max-width:360px){.scenario-summary > div{flex-basis:100%}}
"""

def scenario_summary(items):
    return '<dl class="scenario-summary">' + "".join(
        f'<div><dt>{e(label)}</dt><dd>{e(value)}</dd></div>' for label,value in items
    ) + '</dl>'
