"""Private multi-profile review using the existing assignment planner."""
import json
from collections import Counter, defaultdict
from .assignment_batch import assignment_batch_review, MAX_PROFILES
from .consolidation import placement_index
from .workspace_ui import e, page, intro, metrics, review_table, tr, pretty, module_label, persona_label, choice_list
from .workspace_views import load, select, url


def assignment_batch_view(workspace, query):
    loaded, empty = load(workspace, query, "Library assignments", "assignments")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Multi-profile assignment planning", "Review several Library profiles together at the same destination scopes.", picker)
    body += f'<p><a href="{url(root,"assignments",snapshot=name,mode="plan")}">Single-profile planning</a> · <a href="{url(root,"assignments",snapshot=name)}">Observed assignments</a></p>'
    personas = sorted(bundle["results"])
    if not personas:
        return page("Library assignments",body,workspace.nav(name), context_title="Multi-profile placement")
    persona = query.get("persona") or personas[0]
    if persona not in personas:
        raise ValueError("Unknown device function")
    library = (bundle.get("library") or {}).get("modules",{})
    profiles = {(module, identity) for module, view in library.items() if view.get("status")=="list_parsed"
                for identity, profile in view.get("profiles",{}).items() if isinstance(profile,dict)}
    try:
        chosen = json.loads(query.get("profiles","[]"))
    except (ValueError, TypeError):
        raise ValueError("Invalid profile selection") from None
    if (not isinstance(chosen,list) or len(chosen)>MAX_PROFILES
            or any(not isinstance(row,list) or len(row)!=2 or any(not isinstance(v,str) for v in row)
                   for row in chosen)):
        raise ValueError("Invalid profile selection")
    selected = {tuple(row) for row in chosen}
    if len(selected)!=len(chosen) or not selected<=profiles:
        raise ValueError("Unknown or duplicate Library profile")
    _, scopes, names, recipient_sets = placement_index(bundle["results"][persona]["scopes"])
    allowed = {sid for sid,s in scopes.items() if s["kind"] in ("global","collection","site","group","device")}
    targets = [sid.strip() for sid in query["scope_ids"].split(",")] if query.get("scope_ids") else []
    if len(targets)>100 or len(set(targets))!=len(targets) or not set(targets)<=allowed:
        raise ValueError("Unknown, duplicate or excessive destinations")
    selection = {"mode":"batch","persona":persona,"profiles":json.dumps(sorted(selected),ensure_ascii=False,separators=(",",":")),
                 "scope_ids":",".join(sorted(targets))}
    if not (selected and targets) or query.get("edit") == "1":
        profile_groups = defaultdict(list)
        for m, i in sorted(profiles, key=lambda pair: (module_label(pair[0]).casefold(), pair[1].casefold(), pair)):
            profile_groups[module_label(m)].append((json.dumps([m,i],ensure_ascii=False,separators=(",",":")), m+" / "+i, i, "", (m,i) in selected))
        scope_groups = defaultdict(list)
        scope_name_counts = Counter((scopes[sid]["kind"], names[sid]) for sid in allowed)
        for sid in sorted(allowed,key=lambda sid:(scopes[sid]["kind"]=="device",scopes[sid]["kind"],names[sid].casefold(),sid)):
            known, unknown = recipient_sets[sid]
            display = names[sid]
            if scope_name_counts[(scopes[sid]["kind"], display)] > 1:
                display += " (" + sid + ")"
            scope_groups[pretty(scopes[sid]["kind"])].append((sid, "Select "+names[sid]+" ("+sid+")", display,
                f"{len(known)} known · {len(unknown)} unknown", sid in targets))
        body += ('<section class="placement-selection">' + f'<form class="batch-placement-form" data-placement-form method="get" action="{e(root+"assignments")}">'
                 f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="batch">'
                 + '<div class="batch-placement-top" style="max-width:1120px">'
                 + select("persona",[(p,persona_label(p)) for p in personas],persona,"Device function")
                 + '<div class="batch-placement-actions"><span class="muted">Review only</span><button id="batch-review" type="submit">Review selected profiles and scopes</button>'
                 + f'<a class="button" href="{url(root,"assignments",snapshot=name,mode="batch",persona=persona)}">Clear selection</a></div>'
                 + '</div><p class="muted" id="batch-function-hint">Changing function resets destinations.</p>'
                 + '<div class="batch-placement-pickers"><div class="batch-placement-step"><div class="batch-step-head"><h2>1. Library profiles</h2>'
                 + f'<span id="batch-selection-count" aria-live="polite">Up to {MAX_PROFILES} profiles</span></div>'
                 + choice_list(list(profile_groups.items()),label="Library profiles",attribute="data-batch-profile",placeholder="Find a profile")
                 + '</div><div class="batch-placement-step"><div class="batch-step-head"><h2>2. Common destinations</h2>'
                 + '<span id="batch-target-count" aria-live="polite"></span></div>'
                 + choice_list(list(scope_groups.items()),label="Common destinations",attribute="data-batch-target",placeholder="Find a scope")
                 + '</div>'
                 + '</div><details class="context-help"><summary>Exact selection identifiers</summary>'
                 + f'<label>Selected profiles (JSON pairs)<input id="batch-profiles" name="profiles" value="{e(selection["profiles"])}" maxlength="16000"></label>'
                 + f'<label>Selected scope IDs<input id="batch-targets" name="scope_ids" value="{e(selection["scope_ids"])}" maxlength="4096"></label></details>'
                 + '<p class="placement-feedback" role="status" data-placement-feedback hidden></p></form>'
                 + '</section>')
        body += """<style>
    .batch-placement-form{display:grid!important;grid-template-columns:minmax(0,1fr);gap:18px;align-items:stretch}
    .batch-placement-top,.batch-step-head,.batch-placement-actions{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
    .batch-placement-top label{min-width:200px}.batch-step-head h2{margin:0}
    #batch-function-hint{font-size:12px;margin:-9px 0 0}
    .batch-placement-pickers{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px;align-items:start;max-width:1120px}
    .batch-placement-step{min-width:0}
    @media(max-width:1050px){.batch-placement-pickers{grid-template-columns:1fr;max-width:660px}}
    .batch-step-head{margin-bottom:12px}.batch-step-head span{font-size:12px;color:var(--muted)}
    .batch-placement-actions{justify-content:flex-end;align-self:flex-end;gap:8px}.batch-placement-actions>span{font-size:12px}
    @media(max-width:760px){.batch-placement-actions{justify-content:flex-start;align-self:flex-start}.batch-placement-actions>span{flex-basis:100%}}
    .batch-placement-form .context-help label{display:block;margin:8px 0}.batch-placement-form .context-help input{width:100%;min-width:0}
    </style><script>
    (function(){
     const profiles=document.getElementById('batch-profiles'),targets=document.getElementById('batch-targets');
     const boxes=Array.from(document.querySelectorAll('[data-batch-profile]')),scopes=Array.from(document.querySelectorAll('[data-batch-target]'));
     const form=profiles.form, original=form.elements.namedItem('persona').value;
     const profileKeys=new Set(boxes.map(b=>b.dataset.batchProfile)),scopeKeys=new Set(scopes.map(b=>b.dataset.batchTarget));
     function readProfiles(){try{const rows=JSON.parse(profiles.value);if(!Array.isArray(rows))return null;
     const keys=rows.map(row=>JSON.stringify(row)),set=new Set(keys);
     return keys.length===set.size&&keys.length<=12&&keys.every(key=>profileKeys.has(key))?set:null;}catch(e){return null;}}
     function readTargets(){const keys=targets.value.split(',').map(x=>x.trim()).filter(Boolean),set=new Set(keys);
     return keys.length===set.size&&keys.length<=100&&keys.every(key=>scopeKeys.has(key))?set:null;}
     function sync(){const p=readProfiles(),s=readTargets();boxes.forEach(b=>b.checked=!!p?.has(b.dataset.batchProfile));scopes.forEach(b=>b.checked=!!s?.has(b.dataset.batchTarget));
     document.getElementById('batch-selection-count').textContent=p?p.size+' / 12 selected':'Invalid selection';
     document.getElementById('batch-target-count').textContent=s?s.size+' selected':'Invalid selection';
     const changed=form.elements.namedItem('persona').value!==original;
     const review=document.getElementById('batch-review');
     review.textContent=changed?'Load destinations':'Review selected profiles and scopes';
     review.disabled=!p||!s||(!changed&&(!p.size||!s.size));
     boxes.forEach(b=>b.disabled=!!p&&p.size>=12&&!b.checked);
     scopes.forEach(b=>b.disabled=changed||(!!s&&s.size>=100&&!b.checked));
     const status=form.querySelector('[data-placement-feedback]');
     const message=!p?'Invalid profile identifiers. Correct the exact selection or clear it.':!s?'Invalid destination identifiers. Correct the exact selection or clear it.':
      p.size>=12?'Maximum 12 profiles selected. Deselect a profile to add another.':s.size>=100?'Maximum 100 destinations selected. Deselect a destination to add another.':'';
     status.textContent=message;status.hidden=!message;
     document.getElementById('batch-function-hint').textContent=changed?'Load destinations for the selected function.':'Changing function resets destinations.';}
     boxes.forEach(b=>b.addEventListener('change',()=>{const p=readProfiles()||new Set();if(b.checked){if(p.size>=12){b.checked=false;return;}p.add(b.dataset.batchProfile);}else p.delete(b.dataset.batchProfile);profiles.value=JSON.stringify(Array.from(p,JSON.parse));sync();}));
     scopes.forEach(b=>b.addEventListener('change',()=>{const s=readTargets()||new Set();if(b.checked){if(s.size>=100){b.checked=false;return;}s.add(b.dataset.batchTarget);}else s.delete(b.dataset.batchTarget);targets.value=Array.from(s).join(',');sync();}));
     profiles.addEventListener('input',sync);targets.addEventListener('input',sync);
     form.elements.namedItem('persona').addEventListener('change',()=>{targets.value='';const stale=form.elements.namedItem('persona').value!==original;scopes.forEach(b=>b.disabled=stale);targets.readOnly=stale;sync();});
     sync();
    })();
    </script>"""
        if query.get("export"):
            raise ValueError("Select profiles and destinations before exporting")
        return page("Library assignments",body,workspace.nav(name), context_title="Multi-profile placement")
    result = assignment_batch_review(bundle,persona,sorted(selected),targets)
    from .management_review_export import management_export
    exported, content = management_export(workspace,root,name,bundle,picker,"assignments",selection,result,query,
        kind="multi-profile-assignment-review",title="Multi-profile assignment planning")
    if exported:
        return content
    body = intro("Multi-profile assignment review", f"{len(selected)} selected profiles / {len(targets)} destinations", picker)
    body += '<div data-placement-results data-no-section-index><div class="workspace-actions">'
    body += f'<a class="button primary" href="{url(root,"assignments",snapshot=name,**selection,edit="1")}">Change selection</a>' + content + '</div>'
    body += '<p class="note">Review only. No combined deployment is simulated.</p>'
    body += metrics([("Selected profiles",len(selected),"Distinct exact Library identities"),
                     ("Known recipients",result["known_recipient_count"],"Common observed target union"),
                     ("Profile / recipient pairs",result["profile_recipient_pairs"],"Separate single-profile reviews"),
                     ("Atomic module collisions",len(result["atomic_module_collisions"]),"Multiple selected identities in one atomic module"),
                     ("Selected reference candidates",len(result["selected_reference_candidates"]),"Not complete dependency evidence")])
    if result["atomic_module_collisions"]:
        body += '<section><h2>Atomic module conflicts</h2><p>Review these profiles separately. Multiple identities for a known atomic module are not treated as a valid combined placement.</p>'+review_table(("Module","Selected identities"),[
            tr(e(module_label(row["module"])),e(", ".join(row["identities"]))) for row in result["atomic_module_collisions"]])+'</section>'
    def label(node):
        return module_label(node[0])+" / "+node[1]
    def summary(plan):
        counts=Counter(r["status"] for r in plan["recipients"])
        gaps=sum(r["status"]!="observed" for r in plan["dependencies"]["rows"])
        return tr(e(label((plan["module"],plan["identity"]))),str(len(plan["recipients"])),str(len(plan["unknown_members"])),
            str(counts["different_body"]),str(sum(counts[k] for k in ("individual_evidence_conflict","unqualified","individual_only","ambiguous_collection"))),
            str(gaps),str(len(plan["dependencies"]["truncated_devices"])),
            f'<a href="{url(root,"assignments",snapshot=name,mode="plan",persona=persona,module=plan["module"],identity=plan["identity"],scope_ids=selection["scope_ids"])}">Inspect full profile review</a>')
    body += '<section><h2>Individual profile reviews</h2><p>Every profile retains its original destination, recipient, committed and dependency evidence. No combined deployment is simulated.</p>'+review_table(
        ("Profile","Known devices","Unknown membership","Different effective bodies","Unqualified effective evidence","Reference gaps","Truncated devices","Review"),
        [summary(plan) for plan in result["plans"]],search=True)+'</section>'
    body += '<details class="assignment-support"><summary>Supporting evidence: dependency review</summary><section><h2>Candidate dependency review order</h2><p>Review order only. This is not an execution sequence.</p><details class="context-help"><summary>Reference evidence and limitations</summary><p>Direct Library references remain visible without known recipients. Recipient-specific observations are separate. No Library display-name mapping is assumed to apply to a device. Selecting a prerequisite does not establish its deployment or resolve current absence.</p></details>'+review_table(("Review layer","Selected profiles"),[
        tr(str(index+1),e("; ".join(label(node) for node in layer))) for index,layer in enumerate(result["review_layers"])]) 
    if result["cycle_or_dependent_nodes"]:
        body += '<p class="note">Cycle or dependency on a cycle: '+e("; ".join(label(node) for node in result["cycle_or_dependent_nodes"]))+'</p>'
    body += review_table(("Prerequisite","Consumer","Library field evidence","Known devices","Current target observations"),[
        tr(e(label(row["prerequisite"])),e(label(row["consumer"])),
           e("; ".join(" / ".join(map(str,path)) for path in row["library_paths"]) or "Not established") + ("<small>Conflicting source evidence</small>" if row["library_source_conflict"] else ""),
           str(len(row["devices"])),e(", ".join(pretty(k)+": "+str(v) for k,v in row["states"].items()) or "No recipient observation"))
        for row in result["selected_reference_candidates"]],search=True)+'</section>'
    return page("Library assignments",body+"</details></div>",workspace.nav(name), context_title="Multi-profile assignment review")
