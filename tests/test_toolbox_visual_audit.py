"""Full primary navigation and specialist tool responsive smoke audit.

Only synthetic fixture configuration is rendered or written to preview artifacts.
No external network, real credentials, or tenant captures are used.
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from test_group_review import group_fixture
from test_wireless_review import fixture as wireless_fixture
from test_routing_review import fixture as routing_fixture
from test_nac_policy_review import policy_fixture
from test_management_workbench_browser import served, sync_playwright


def audit_browser(playwright):
    engine=os.environ.get("CENTRAL_UI_BROWSER","chromium")
    if engine=="chromium":
        return playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
    if engine not in ("firefox","webkit"):
        raise ValueError("Unknown UI qualification browser")
    return getattr(playwright,engine).launch()


def audit_viewports():
    baseline=((1440,900,"light"),(390,844,"light"),(1440,900,"dark"))
    if os.environ.get("CENTRAL_UI_EXTENDED")=="1":
        return baseline+((320,844,"light"),(390,844,"dark"),(768,1024,"light"),
                         (320,844,"dark"),(768,1024,"dark"),
                         (1280,720,"light"),(1920,1080,"light"),(2560,1440,"light"))
    return baseline


def assert_mobile_layout(test,surface,label):
    # These three previously measured defects are now regression gates.
    for flag in ("sticky_action_clips_columns","first_result_below_fold"):
        test.assertNotIn(flag,surface["review_flags"],(label,flag,surface["worklists"]))


def synthetic_bundle():
    bundle = group_fixture()
    bundle["results"]["CAMPUS_AP"] = wireless_fixture()["results"]["CAMPUS_AP"]
    # Add positive routing evidence to an existing synthetic switch.
    for module in ("vlan-interfaces", "vrfs", "bgp"):
        source = routing_fixture()["results"]["ACCESS_SWITCH"]["modules"][module]
        source["scope_results"][0]["scope"] = "3"
        bundle["results"]["ACCESS_SWITCH"]["modules"][module] = source
    bundle["nac_configuration"] = policy_fixture()["nac_configuration"]
    # Synthetic registrations include healthy and actionable examples.
    bundle["nac_registrations"] = {"status": "count_confirmed", "count_confirmed": True, "rows": [
        {"id": "demo-1", "displayName": "Meeting room printer", "macAddress": "02:00:00:00:00:01", "enable": True, "staticTags": ["t1"]},
        {"id": "demo-2", "displayName": "Workshop printer", "macAddress": "02:00:00:00:00:01", "enable": True, "staticTags": ["t1"]},
        {"id": "demo-3", "displayName": "Warehouse scanner", "macAddress": "02:00:00:00:00:02", "enable": True, "staticTags": ["unresolved-demo-tag"]},
        {"id": "demo-4", "displayName": "Retired terminal", "macAddress": "02:00:00:00:00:03", "enable": False, "staticTags": ["t2"]},
        {"id": "demo-5", "displayName": "Office phone", "macAddress": "02:00:00:00:00:04", "enable": True, "staticTags": ["t1"]},
    ]}
    bundle["library"]["modules"]["roles"] = {"status": "list_parsed", "count_confirmed": True,
        "profiles": {"employee": {"name": "employee"}, "other": {"name": "other"}}}
    return bundle


def populated_states():
    bundle=synthetic_bundle()
    # A targeted device handoff requires a unique captured serial, not just a scope ID.
    for scope in bundle["results"]["ACCESS_SWITCH"]["scopes"]:
        if scope["kind"]=="device":
            scope["metadata"]={**(scope.get("metadata") or {}),"serial":"SYNTHETIC-"+scope["id"]}
    records=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
    for sid, label in (("3","Reference example"),("4","Comparison example")):
        next(row for row in records if row["scope"]==sid)["effective_view"]["profiles"]["777"]={"vlan":777,"name":label}
    # Explicit port settings exercise both distinct submitted review modes.
    for sid, mtu in (("3",1500),("4",9000)):
        port_row=next(row for row in bundle["results"]["ACCESS_SWITCH"]["modules"]["ethernet-interfaces"]["scope_results"] if row["scope"]==sid)
        port_row["effective_view"]={"status":"list_parsed","profiles":{"1/1/1":{"name":"1/1/1","mtu":mtu,"poe":{"enable":True}}}}
    anyrole={"type":"ADDRESS_ANY"}
    rule={"position":1,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_ANY","source":anyrole,"destination":anyrole},"action":{"type":"ALLOW"}}
    bundle["library"]["modules"]["policies"]={"status":"list_parsed","profiles":{"synthetic-policy":{"name":"synthetic-policy","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[rule]}}}}
    acl_rule={"position":1,"src-role":"source","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
    bundle["library"]["modules"]["role-acls"]={"status":"list_parsed","profiles":{"synthetic-acl":{"acl-type":"ACL_IPV4","rules":[acl_rule]}}}
    scenarios=(
        ("group-members","scopes",{"mode":"groups","persona":"ACCESS_SWITCH","group":"7"},"#group-members"),
        ("group-change-review","scopes",{"mode":"groups","persona":"ACCESS_SWITCH","group":"7","group_task":"plan"},".group-task-controls"),
        ("project-create","assessment",{"mode":"projects","project_task":"create"},"#create-project-form"),
        ("project-import","assessment",{"mode":"projects","project_task":"import"},"#portable-template-form"),
        ("audit-collection-editor","assessment",{"mode":"audit-collections","collection_task":"edit"},"#audit-structured"),
        ("custom-audit-result","assessment",{"mode":"audit-rules","persona":"ACCESS_SWITCH","module":"layer2-vlan","field":"vlan","operator":"equals","expected":"777","scope":"3","identity":"777"},"#custom-audit-results"),
        ("prior-opportunity","remediation",{"task":"opportunity"},"main [name=previous]"),
        ("saved-standards","standards",{"task":"saved"},"main h1"),
        ("policy-flow-result","advanced",{"workflow":"flow","identity":"synthetic-policy","source_role":"source","destination_role":"destination","protocol":"IP_TCP","source_port":"49152","destination_port":"443","established":"false"},"#policy-flow-results"),
        ("role-acl-result","advanced",{"workflow":"acl-flow","identity":"synthetic-acl","source_role":"source","vrf":"default","destination":"192.0.2.0/24"},"#acl-rule-results"),
        ("port-selected","advanced",{"workflow":"port-designer","persona":"ACCESS_SWITCH","device":"3","ports":"3:1/1/1","fields":"mtu","action":"search"},".selected-port"),
        ("consolidation","advisor",{"finding":"remove_override"},"#advisor-table"),
        ("assessment","assessment",{},"#bulk-review-table"),
        ("comparison","compare",{"persona":"ACCESS_SWITCH","left":"3","right":"4","module":"layer2-vlan"},"#comparison-findings"),
        ("vlan-lifecycle","scopes",{"persona":"ACCESS_SWITCH","mode":"vlan-lifecycle","identity":"1"},"#vlan-lifecycle-worklist"),
        ("library-visibility","library",{"module":"layer2-vlan"},"select[name=visibility]"),
        ("assignment-matrix","library",{"mode":"assignment-matrix","persona":"ACCESS_SWITCH","module":"layer2-vlan"},".assignment-matrix"),
        ("assignment-preview","assignments",{"mode":"plan","persona":"ACCESS_SWITCH","module":"roles","identity":"employee","scope_ids":"3"},"[data-placement-results]"),
        ("device-review","scopes",{"mode":"device","persona":"ACCESS_SWITCH","device":"3"},"#device-module-worklist"),
        ("device-investigation","scopes",{"mode":"practical","persona":"ACCESS_SWITCH","scope":"3","module":"layer2-vlan"},"main pre"),
        ("device-investigation-result","scopes",{"mode":"practical","practical_task":"result"},"main select[name=review_report]"),
        ("wireless-profile","scopes",{"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"},"details.fleet-variant"),
        ("coverage-search","coverage",{"coverage_table":"library","coverage_q":"layer2-vlan"},"#coverage-library"),
        ("nac-policies","nac",{},"#nac-policies"),
        ("port-profile-review","advanced",{"workflow":"port-designer","persona":"ACCESS_SWITCH","ports":"3:1/1/1\\n4:1/1/1".replace("\\n","\n"),"fields":"poe,mtu"},"main h1"),
        ("port-template-review","advanced",{"workflow":"port-designer","persona":"ACCESS_SWITCH","ports":"3:1/1/1\\n4:1/1/1".replace("\\n","\n"),"fields":"mtu","template":json.dumps({"mtu":1500})},"main h1"),
        ("vlan-identity-review","scopes",{"persona":"ACCESS_SWITCH","mode":"vlan-lifecycle","identity":"20","expected_name":"Office"},"main h1"),
    )

    return bundle, scenarios


def historical_states(directory):
    """Separate same-tenant synthetic captures; do not alter the default-route fixture."""
    from test_configuration_history import snapshot
    from aruba_central.local_standards import create_standard
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    before,current,unknown="config-audit-base.json","config-audit-current.json","config-audit-unknown.json"
    baseline,anchor=snapshot(),snapshot("Changed")
    baseline["captured_at"]="2026-01-01T12:00:00+00:00"
    anchor["captured_at"]="2026-01-02T12:00:00+00:00"
    for filename,data in ((before,baseline),(current,anchor),(unknown,snapshot())):
        (directory/filename).write_text(json.dumps(data))
    standard=create_standard(directory,name="Synthetic VLAN standard",snapshot=current,
                             baseline_name=before,persona="ACCESS_SWITCH",reference="3",
                             module="all",target="2",confirmed=True)
    common={"previous":before,"confirmed":"yes"}
    scenarios=(
        ("historical-drift","drift",common,"#group-drift"),
        ("historical-workload","assessment",{"mode":"history",**common},"#workload-history-results"),
        ("historical-trends","trends",{"standard":standard["id"],"confirmed":"yes"},"#historical-compliance-results"),
        ("historical-timeline","drift",{"mode":"timeline","persona":"Library","module":"layer2-vlan","identity":"20","confirmed":"yes"},"#profile-timeline-results"),
        ("historical-standard-assessment","standards",{"task":"assess","baseline":before,"persona":"ACCESS_SWITCH","reference":"3","module":"all","target":"2","confirmed":"yes"},"#standard-results"),
        ("historical-standard-saved","standards",{"task":"saved","standard":standard["id"],"confirmed":"yes"},"#standard-results"),
    )
    return current,scenarios


def task_surface_metrics(tab):
    """Measure content inside scroll containers too; page overflow alone misses clipping."""
    return tab.evaluate("""() => {
        const main=document.querySelector('main');
        const visible=e=>{
            if(!e.getClientRects().length||e.closest('[hidden],template')||getComputedStyle(e).visibility==='hidden')return false;
            for(let p=e.parentElement;p&&p!==main;p=p.parentElement){
                if(p.tagName==='DETAILS'&&!p.open&&!p.querySelector(':scope > summary')?.contains(e))return false;
            }
            return true;
        };
        const top=e=>Math.round(e.getBoundingClientRect().top+window.scrollY);
        const tables=[...main.querySelectorAll('table')].filter(e=>visible(e)&&!e.closest('table table,template'));
        const worklists=tables.map(t=>{
            const scroll=t.closest('.table-scroll');
            const row=[...t.querySelectorAll(':scope > tbody > tr')].find(visible);
            const sticky=[...t.querySelectorAll(':scope > thead > tr > th')].some(c=>getComputedStyle(c).position==='sticky'&&getComputedStyle(c).right!=='auto');
            const horizontal=!!scroll&&scroll.scrollWidth>scroll.clientWidth+2;
            return {table_y:top(t),first_row_y:row?top(row):null,
                columns:t.querySelector(':scope > thead > tr')?.cells.length??0,
                section:t.closest('section')?.querySelector('h2,h3')?.textContent.trim()??null,
                column_labels:[...t.querySelectorAll(':scope > thead > tr > th')].map(c=>c.textContent.trim()),
                horizontal_scroll:horizontal,sticky_action:sticky,
                clipped_by_sticky_action:horizontal&&sticky,
                scroll_width:scroll?.scrollWidth??null,available_width:scroll?.clientWidth??null};
        });
        const forms=[...main.querySelectorAll('form')].filter(visible);
        const primary=[...main.querySelectorAll('button[type=submit],a.primary,button.primary')].filter(e=>visible(e)&&!e.disabled);
        const filters=[...main.querySelectorAll('select,input[type=search],input:not([type])')].filter(visible);
        // Native select scrollWidth can reflect a long unselected option or the
        // underlying transparent native control. Record it, but independently
        // evaluate the displayed selected label rather than treating it as clipping.
        const canvas=document.createElement('canvas').getContext('2d');
        const selectedValues=[...main.querySelectorAll('select')].filter(e=>visible(e)&&!e.multiple&&e.size<=1).map(select=>{
            const value=select.selectedOptions[0]?.label||'';
            const style=getComputedStyle(select), rect=select.getBoundingClientRect();
            const shell=select.parentElement?.matches('.select-value-shell')?select.parentElement:null;
            const display=shell?.querySelector(':scope > .select-value-display');
            const wrapped=!!shell?.hasAttribute('data-wrapped-value');
            const nativeExcess=Math.max(0,select.scrollWidth-select.clientWidth);
            let status='native_fit_estimate',textWidth=null,available=null;
            if(wrapped){
                if(!display||!visible(display)||display.textContent!==value)status='wrapped_missing_or_mismatch';
                else{
                    const bounds=display.getBoundingClientRect(),css=getComputedStyle(display);
                    const right=bounds.right-parseFloat(css.borderRightWidth)-parseFloat(css.paddingRight);
                    const left=bounds.left+parseFloat(css.borderLeftWidth)+parseFloat(css.paddingLeft);
                    const top=bounds.top+parseFloat(css.borderTopWidth);
                    const bottom=bounds.bottom-parseFloat(css.borderBottomWidth);
                    const range=document.createRange();range.selectNodeContents(display);
                    const lines=[...range.getClientRects()];
                    status=lines.some(r=>r.right>right+2||r.left<left-2||r.top<top-2||r.bottom>bottom+2)
                        ?'wrapped_text_overflow':'wrapped_readable';
                }
            }else if(canvas){
                canvas.font=style.fontStyle+' '+style.fontWeight+' '+style.fontSize+' '+style.fontFamily;
                textWidth=Math.round(canvas.measureText(value).width*10)/10;
                // This is a conservative estimate, not pixel inspection of the
                // platform-native popup or a claim about every OS's chrome.
                available=Math.max(0,select.clientWidth-parseFloat(style.paddingLeft||0)-Math.max(28,parseFloat(style.paddingRight||0))-4);
                if(textWidth>available+2)status='native_label_review';
            }else status='native_measure_unavailable';
            return {name:select.name||select.id||select.getAttribute('aria-label')||'unnamed',
                selected_label:value,wrapped,status,native_scroll_excess:nativeExcess,
                control_width:Math.round(rect.width),text_width:textWidth,estimated_available:available};
        });
        const topVisible=worklists.find(w=>w.first_row_y!==null);
        const firstForm=forms[0];
        const firstAction=primary[0];
        return {viewport_width:window.innerWidth,viewport_height:window.innerHeight,
            first_result_row_y:topVisible?.first_row_y??null,
            first_form_y:firstForm?top(firstForm):null,
            first_primary_action_y:firstAction?top(firstAction):null,
            visible_forms:forms.length,visible_filters:filters.length,
            wrapped_selects:filters.filter(e=>e.closest('[data-wrapped-value]')).map(e=>e.name||e.id||'unnamed'),
            visible_saved_filters:[...main.querySelectorAll('a,button')].filter(e=>visible(e)&&e.textContent.trim()==='Saved filters').length,
            worklists,selected_value_review:selectedValues,
            review_flags:[
                ...(selectedValues.some(v=>v.status==='wrapped_missing_or_mismatch'||v.status==='wrapped_text_overflow')?['wrapped_selected_value_defect']:[]),
                ...(topVisible&&topVisible.first_row_y>=window.innerHeight?['first_result_below_fold']:[]),
                ...(!topVisible&&firstAction&&top(firstAction)>=window.innerHeight?['setup_action_below_fold']:[]),
                ...(worklists.some(w=>w.clipped_by_sticky_action)?['sticky_action_clips_columns']:[]),
                ...(worklists.some(w=>w.horizontal_scroll)?['horizontal_scroll_required']:[]),
                ...(forms.length>1?['multiple_forms_review_purpose']:[])
            ]};
    }""")


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ToolboxVisualAudit(unittest.TestCase):
    def test_responsive_record_table_accessibility_and_sorting(self):
        from aruba_central.workspace_ui import page,table,tr
        rows=[tr("Switch "+str(i),str(i),"Office",'<button type="button">Inspect</button>') for i in range(1,13)]
        html=page("Record test",'<section><h2>Switch evidence</h2>'+table(("Device","Count","Site",""),rows,search=True,mobile_records=True)+'</section>')
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(html)
                grid=tab.locator("[data-mobile-records]")
                records=grid.get_by_role("table",name="Switch evidence")
                self.assertEqual(records.get_by_role("columnheader",name="Count").count(),1)
                self.assertEqual(records.get_by_role("columnheader",name="Actions").count(),1)
                self.assertEqual(records.get_by_role("cell",name="12",exact=True).count(),1)
                header=records.locator("th").nth(1)
                cell=records.locator("tbody tr").first.locator("td").nth(1)
                self.assertEqual(cell.get_attribute("headers"),header.get_attribute("id"))
                self.assertEqual(cell.text_content(),"1")
                self.assertEqual(cell.locator(".record-label").get_attribute("aria-hidden"),"true")
                self.assertEqual(records.locator("thead button").first.get_attribute("tabindex"),"-1")
                snapshot=records.aria_snapshot()
                self.assertIn('columnheader "Count"',snapshot)
                grid.get_by_role("combobox",name="Sort records").select_option("1:-1")
                self.assertEqual(records.locator("tbody tr").first.locator("td").nth(1).text_content(),"12")
                self.assertEqual(header.get_attribute("aria-sort"),"descending")
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                tab.set_viewport_size({"width":1440,"height":900})
                tab.wait_for_function("document.querySelector(\'[data-mobile-records] thead button\').getAttribute(\'tabindex\')===null")
                records.get_by_role("button",name="Count",exact=True).click()
                self.assertEqual(records.locator("tbody tr").first.locator("td").nth(1).text_content(),"1")
                tab.set_viewport_size({"width":320,"height":844})
                tab.wait_for_function("document.querySelector(\'[data-mobile-records] thead button\').getAttribute(\'tabindex\')===\'-1\'")
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),322)
            finally:
                browser.close()

    def test_primary_and_specialist_routes_at_desktop_and_mobile_widths(self):
        name = "config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(synthetic_bundle()))
            workspace = Workspace(directory)
            entries = []
            for _, group in NAVIGATION:
                entries.extend(group)
            entries.extend(WORKBENCHES)
            entries.extend(QUICK_WORKBENCHES)
            self.assertEqual(len({entry[1] for entry in entries}),len(entries))
            from aruba_central.workspace_ui import navigation
            nav = navigation('/local/',name)
            for _, label, _, _, _, _ in entries:
                self.assertIn('data-nav="'+label+'"',nav)
            preview = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
            output = Path(preview)/"toolbox-audit" if preview else None
            if output:
                output.mkdir(parents=True, exist_ok=True)
            results = []
            with served(workspace) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                tab = browser.new_page(viewport={"width":1440,"height":900}, color_scheme="light")
                tab.set_default_timeout(5000)
                errors = []
                tab.on("pageerror", lambda exc: errors.append(str(exc)))
                try:
                    for index, (route, label, _, _, _, params) in enumerate(entries):
                        with self.subTest(route=route, label=label):
                            errors.clear()
                            tab.set_viewport_size({"width":1440,"height":900})
                            target = address+("report" if route=="find" else route)+"?"+urlencode({"snapshot":name,**params})
                            self.assertEqual(tab.goto(target).status,200)
                            self.assertEqual(tab.locator("main h1").count(),1)
                            # Each server-filtered worklist has exactly one full-dataset search.
                            if label == "Consolidation":
                                self.assertEqual(tab.locator("main #finding-type").count(),1)
                                self.assertEqual(tab.locator("main [data-advisor-category]").count(),0)
                            elif label == "Device overrides":
                                self.assertEqual(tab.locator("main input[name=q]").count(),1)
                                self.assertEqual(tab.locator(".worklist [data-table-search]").count(),0)
                            elif label == "Library assignments":
                                self.assertEqual(tab.locator("main input[name=assignment_q]").count(),1)
                                worklist=tab.locator("section").filter(has=tab.get_by_role("heading",name="Assignment worklist",exact=True))
                                self.assertEqual(worklist.locator("[data-table-search]").count(),0)
                            elif label == "Configuration":
                                self.assertTrue(tab.get_by_role("heading",name="Captured profiles").is_visible())
                                self.assertFalse(tab.get_by_role("link",name="Search all captured configuration").is_visible())
                            elif label == "Multi-scope comparison":
                                self.assertTrue(tab.locator("select[name=scope1]").is_visible())
                                self.assertTrue(tab.locator("select[name=scope2]").is_visible())
                                self.assertFalse(tab.locator("select[name=scope3]").is_visible())
                            elif label == "Custom configuration audit":
                                self.assertTrue(tab.locator("#audit-typed-value").is_visible())
                                self.assertFalse(tab.locator("#audit-raw-value").is_visible())
                            elif label == "Individual profile evidence":
                                self.assertEqual(tab.locator("main input[name=q]").count(),1)
                                self.assertEqual(tab.locator("main [data-table-search]").count(),0)
                            elif label == "Coverage":
                                for section in ("qualification","contracts","gaps","visibility","structured","library"):
                                    worklist=tab.locator("#coverage-"+section)
                                    self.assertEqual(worklist.locator("input[name=coverage_q]").count(),1)
                                    self.assertEqual(worklist.locator("[data-table-search]").count(),0)
                            heading = tab.locator("main h1").inner_text()
                            entry = {"tool":label,"heading":heading,"viewports":[]}
                            slug = str(index+1).zfill(2)+"-"+ "".join(c.lower() if c.isalnum() else "-" for c in label)
                            for width, height, theme in audit_viewports():
                                tab.set_viewport_size({"width":width,"height":height})
                                tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                                tab.evaluate("window.scrollTo(0,0)")
                                tab.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                                metrics = tab.evaluate("""() => {
                                    const main=document.querySelector('main');
                                    // Chromium can retain layout boxes inside closed details.
                                    // Exclude collapsed content explicitly, but retain its summary.
                                    const visible=e=>{
                                        if(!e.getClientRects().length||getComputedStyle(e).visibility==='hidden'||e.closest('[hidden],template'))return false;
                                        for(let p=e.parentElement;p&&p!==main;p=p.parentElement){
                                            if(p.tagName==='DETAILS'&&!p.open){
                                                const summary=p.querySelector(':scope > summary');
                                                if(!summary||!summary.contains(e))return false;
                                            }
                                        }
                                        return true;
                                    };
                                    const prose=[...main.querySelectorAll('p')].filter(e=>visible(e)&&!e.closest('template'));
                                    const grids=[...main.querySelectorAll('.data-grid')].filter(visible);
                                    const direct=(grid,selector)=>grid.querySelector(':scope > '+selector);
                                    const summaries=grids.map(grid=>{
                                        const body=direct(grid,'.table-scroll > table > tbody');
                                        const scroll=direct(grid,'.table-scroll');
                                        const toolbar=direct(grid,'.table-toolbar');
                                        const size=toolbar?.querySelector('[data-page-size]');
                                        return {rows:body?.rows.length??0,columns:direct(grid,'.table-scroll > table > thead > tr')?.cells.length??0,
                                            width:Math.round(grid.getBoundingClientRect().width),narrow:grid.hasAttribute('data-narrow-grid'),
                                            empty:grid.hasAttribute('data-empty-grid'),table_visible:!!scroll&&visible(scroll),
                                            toolbar_visible:!!toolbar&&visible(toolbar),page_size_visible:!!size&&visible(size)};
                                    });
                                    const pickers=[...main.querySelectorAll('[data-choice-list]')].filter(visible);
                                    const controls=[...main.querySelectorAll('select,input:not([type=hidden]),button')].filter(visible);
                                    const firstTable=[...main.querySelectorAll('table')].find(visible);
                                    return {width:document.documentElement.scrollWidth,
                                        worklists:summaries,pickers:pickers.length,
                                        headings:[...main.querySelectorAll('h2')].filter(visible).length,
                                        visible_controls:controls.length,
                                        visible_searches:controls.filter(e=>e.matches('input[type=search]')).length,
                                        collapsed_evidence:[...main.querySelectorAll('details:not([open])')].filter(visible).length,
                                        visible_words:main.innerText.trim().split(/\s+/).filter(Boolean).length,
                                        prose_words:prose.reduce((n,e)=>n+e.innerText.trim().split(/\s+/).filter(Boolean).length,0),
                                        first_table_y:firstTable?.getBoundingClientRect().top??null,
                                        overflow_candidates:[...document.querySelectorAll('body *')].filter(e=>visible(e)&&!e.closest('.table-scroll,template,dialog')&&(e.getBoundingClientRect().right>window.innerWidth+2||(e.clientWidth>0&&e.scrollWidth-e.clientWidth>2&&getComputedStyle(e).overflowX==='visible'))).slice(0,24).map(e=>({tag:e.tagName,cls:typeof e.className==='string'?e.className:'',width:Math.round(e.getBoundingClientRect().width),right:Math.round(e.getBoundingClientRect().right),client:e.clientWidth,scroll:e.scrollWidth}))};
                                }""")
                                task_surface=task_surface_metrics(tab)
                                self.assertNotIn("wrapped_selected_value_defect",task_surface["review_flags"],(label,task_surface["selected_value_review"]))
                                if width in (1280,1440) and label in ("Library assignments","Routing configuration","Scope health"):
                                    self.assertNotIn("sticky_action_clips_columns",task_surface["review_flags"],(label,task_surface["worklists"]))
                                if width==768:
                                    for flag in ('sticky_action_clips_columns',):
                                        self.assertNotIn(flag,task_surface['review_flags'],(label,task_surface['worklists']))
                                if width==320 and label in ("Coverage","Device overrides"):
                                    assert_mobile_layout(self,task_surface,label)
                                if width==390:
                                    assert_mobile_layout(self,task_surface,label)
                                    if label=="Library":
                                        self.assertTrue(tab.locator("main [data-mobile-records]").first.is_visible())
                                if width==390 and label in ("Engineering","Unresolved references","Observed references","Configuration placement optimizer","Network architecture documentation"):
                                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width+2, label)
                                if width==390 and label in ("Engineering","Unresolved references","Observed references"):
                                    observations=tab.locator("#reference-observations")
                                    self.assertTrue(observations.locator("[data-mobile-records]").is_visible())
                                    self.assertLess(observations.bounding_box()["y"],780)
                                if width==390 and label=="Configuration placement optimizer":
                                    records=tab.locator("#scenario-results [data-mobile-records]")
                                    self.assertTrue(records.is_visible())
                                    self.assertLessEqual(records.locator(".table-scroll").evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                                    compare=records.get_by_role("button",name="Compare alternatives").first
                                    compare.click()
                                    self.assertTrue(tab.locator("#workspace-inspector").is_visible())
                                    self.assertIn("Additional recipients",tab.locator("#workspace-inspector-body").inner_text())
                                    tab.locator("#workspace-close").click()
                                    self.assertTrue(compare.evaluate("el=>document.activeElement===el"))
                                entry["viewports"].append({"width":width,"height":height,"theme":theme,**metrics,
                                                           "task_surface":task_surface})
                                if output and (width in (390,1440) or (width==320 and label in ("Coverage","Device overrides","Remediation verification","Switch security","Customer assessment report")) or (width==768 and label in ("Configuration assessment","Consolidation","Device overrides","Inventory","Library assignments","Routing configuration","Scope health","Scope membership")) or (width in (1280,1920,2560) and label in ("Overview","Configuration","Coverage","Consolidation","Configuration assessment","Compare","Customer assessment report","Library assignments","Scope health")) or metrics["width"]>width+2):
                                    tab.screenshot(path=str(output/(slug+"-"+str(width)+"-"+theme+".png")),animations="disabled")
                                self.assertLessEqual(metrics["width"],width+2, str(metrics["overflow_candidates"]))
                                for grid in metrics["worklists"]:
                                    if grid["narrow"]:
                                        self.assertLessEqual(grid["width"],min(width,760) + 2, grid)
                                    if grid["rows"] <= 30:
                                        self.assertFalse(grid["page_size_visible"],grid)
                                    if grid["empty"]:
                                        self.assertFalse(grid["table_visible"],grid)
                                        self.assertFalse(grid["toolbar_visible"],grid)
                                if label == "Coverage":
                                    self.assertEqual(len(metrics["worklists"]),1,metrics)
                                if label == "Multi-profile placement":
                                    self.assertEqual(metrics["pickers"],2)
                                if label == "Multi-profile placement" and width == 1440:
                                    self.assertLessEqual(tab.locator("#batch-review").bounding_box()["y"],height-60)
                            self.assertEqual(errors,[])
                            results.append(entry)
                finally:
                    browser.close()
                    if output:
                        (output/"layout-audit.json").write_text(json.dumps(results,indent=2),encoding="utf-8")

    def test_populated_workflows_are_usable_across_viewports(self):
        bundle,scenarios=populated_states()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            capture=Path(directory)/name
            capture.write_text(json.dumps(bundle))
            original=capture.read_bytes()
            preview=os.environ.get("CENTRAL_UI_PREVIEW_DIR")
            output=Path(preview)/"populated-workflows" if preview else None
            if output:
                output.mkdir(parents=True,exist_ok=True)
            results=[]
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    errors=[]
                    tab.on("pageerror",lambda exc:errors.append(str(exc)))
                    for slug,route,params,selector in scenarios:
                        with self.subTest(workflow=slug):
                            errors.clear()
                            response=tab.goto(address+route+"?"+urlencode({"snapshot":name,**params}))
                            self.assertEqual(response.status,200)
                            if slug == "nac-policies":
                                tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                            target=tab.locator(selector).first
                            self.assertTrue(target.is_visible(),slug)
                            if slug in ("port-profile-review","port-template-review"):
                                self.assertEqual(tab.locator("#port-design-form").count(),0)
                                self.assertEqual(tab.get_by_role("link",name="Change selection").count(),1)
                                self.assertEqual(tab.locator("main [data-no-section-index]").count(),1)
                                self.assertIn("Port template review" if slug=="port-template-review" else "Port profile review",target.inner_text())
                            if slug=="vlan-identity-review":
                                self.assertEqual(target.inner_text(),"VLAN identity review")
                                self.assertEqual(tab.locator("#vlan-lifecycle-worklist").count(),0)
                            entry={"workflow":slug,"viewports":[]}
                            results.append(entry)
                            for width,height,theme in audit_viewports():
                                tab.set_viewport_size({"width":width,"height":height})
                                tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                                tab.evaluate("window.scrollTo(0,0)")
                                tab.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2,slug)
                                self.assertTrue(target.is_visible(),slug)
                                surface=task_surface_metrics(tab)
                                self.assertNotIn("wrapped_selected_value_defect",surface["review_flags"],(slug,surface["selected_value_review"]))
                                if slug=="audit-collection-editor":
                                    self.assertNotIn("setup_action_below_fold",surface["review_flags"],surface)
                                if slug=="library-visibility":
                                    self.assertFalse(any(value["status"]=="native_label_review" and value["name"]=="module"
                                                         for value in surface["selected_value_review"]),surface["selected_value_review"])
                                if width==1440 and slug=="library-visibility":
                                    self.assertNotIn("sticky_action_clips_columns",surface["review_flags"],surface["worklists"])
                                if width==768:
                                    for flag in ('sticky_action_clips_columns',):
                                        self.assertNotIn(flag,surface['review_flags'],(slug,surface['worklists']))
                                if width==390:
                                    assert_mobile_layout(self,surface,slug)
                                if width==390 and slug=="vlan-identity-review":
                                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width+2)
                                entry["viewports"].append({"width":width,"height":height,"theme":theme,**surface})
                                if output and (width in (390,1440) or (width in (320,768,1280,1920,2560) and slug in ("assessment","consolidation","comparison","library-visibility","assignment-matrix","policy-flow-result","role-acl-result","group-members","port-selected"))):
                                    tab.screenshot(path=str(output/f"{slug}-{width}-{theme}.png"),animations="disabled")
                            self.assertEqual(errors,[])
                finally:
                    browser.close()
                    if output:
                        (output/"task-surface-audit.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
            self.assertEqual(capture.read_bytes(),original)


    def test_submitted_history_tasks_prioritize_results_and_retain_context(self):
        with tempfile.TemporaryDirectory() as directory:
            name,scenarios=historical_states(directory)
            captures={path:path.read_bytes() for path in Path(directory).glob("config-audit-*.json")}
            preview=os.environ.get("CENTRAL_UI_PREVIEW_DIR")
            output=Path(preview)/"historical-workflows" if preview else None
            if output:
                output.mkdir(parents=True,exist_ok=True)
            results=[]
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    errors=[]
                    tab.on("pageerror",lambda exc:errors.append(str(exc)))
                    for slug,route,params,selector in scenarios:
                        with self.subTest(workflow=slug):
                            errors.clear()
                            tab.set_viewport_size({"width":1440,"height":900})
                            self.assertEqual(tab.goto(address+route+"?"+urlencode({"snapshot":name,**params})).status,200)
                            target=tab.locator(selector)
                            self.assertTrue(target.is_visible(),slug)
                            self.assertGreater(target.locator("table tbody tr").count(),0,slug)
                            if slug=="historical-drift":
                                self.assertEqual(target.locator("input[name=group_q]").count(),0)
                            if slug=="historical-timeline":
                                self.assertIn("Timestamp unavailable",target.inner_text())
                            if slug=="historical-trends":
                                self.assertEqual(target.locator("time.history-timestamp").first.text_content(),"2026-01-01T12:00:00+00:00")
                            change=tab.locator("#history-selection")
                            self.assertTrue(change.locator(":scope > summary").is_visible())
                            self.assertFalse(change.evaluate("el=>el.open"))
                            self.assertEqual(change.locator("form:visible").count(),0)
                            entry={"workflow":slug,"viewports":[]}
                            results.append(entry)
                            for width,height,theme in audit_viewports():
                                tab.set_viewport_size({"width":width,"height":height})
                                tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                                tab.evaluate("window.scrollTo(0,0)")
                                tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                                surface=task_surface_metrics(tab)
                                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2,slug)
                                self.assertNotIn("wrapped_selected_value_defect",surface["review_flags"],surface)
                                if width in (320,390,768):
                                    assert_mobile_layout(self,surface,slug)
                                if slug=="historical-trends" and width in (1280,1440):
                                    self.assertLessEqual(target.locator(".table-scroll").evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                                    self.assertTrue(all(height>=24 for height in target.locator(".history-review-link").evaluate_all("items=>items.map(el=>el.getBoundingClientRect().height)")))
                                self.assertLess(surface["first_result_row_y"],height,(slug,surface))
                                entry["viewports"].append({"width":width,"height":height,"theme":theme,**surface})
                                if output and width in (390,1440,1280):
                                    tab.screenshot(path=str(output/f"{slug}-{width}-{theme}.png"),animations="disabled")
                            change.locator(":scope > summary").click()
                            self.assertTrue(change.evaluate("el=>el.open"))
                            self.assertGreater(change.locator("form:visible").count(),0)
                            self.assertTrue(change.locator("form input[name=confirmed]").first.evaluate("el=>el.type==='hidden'?el.value==='yes':el.checked"))
                            if "previous" in params:
                                self.assertEqual(change.locator("select[name=previous]").input_value(),params["previous"])
                            if "standard" in params:
                                self.assertEqual(change.locator("select[name=standard]").input_value(),params["standard"])
                            if slug=="historical-timeline":
                                self.assertEqual(change.locator("input[name=identity]").input_value(),"20")
                            change.locator(":scope > summary").click()
                            self.assertFalse(change.evaluate("el=>el.open"))
                            if slug=="historical-workload":
                                tab.set_viewport_size({"width":1440,"height":900})
                                links=tab.locator(".workload-transition-actions > a")
                                self.assertGreater(links.count(),0)
                                self.assertTrue(all(height>=24 for height in links.evaluate_all("items=>items.map(el=>el.getBoundingClientRect().height)")))
                                self.assertEqual(tab.locator(".workload-transition-actions").first.locator("xpath=ancestor::table[@data-sticky-action]").count(),0)
                            if slug=="historical-timeline":
                                tab.set_viewport_size({"width":390,"height":844})
                                control=target.get_by_role("button",name="Inspect observation").last
                                control.click()
                                self.assertTrue(tab.locator("#workspace-inspector").is_visible())
                                self.assertIn("Changed",tab.locator("#workspace-inspector-body").inner_text())
                                tab.locator("#workspace-close").click()
                                self.assertTrue(control.evaluate("el=>document.activeElement===el"))
                            self.assertEqual(errors,[])
                finally:
                    browser.close()
                    if output:
                        (output/"historical-task-audit.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
            self.assertEqual({path:path.read_bytes() for path in captures},captures)


class WorkflowLauncherTests(unittest.TestCase):
    def test_manual_acceptance_fixture_refuses_existing_destination(self):
        from prepare_ui_acceptance import prepare
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/"operator-review"
            prepare(target)
            manifest=json.loads((target/"scenarios.json").read_text())
            self.assertTrue(manifest["synthetic_only"])
            self.assertEqual(len(manifest["current"]["scenarios"]),len(populated_states()[1]))
            self.assertEqual(len(manifest["historical"]["scenarios"]),6)
            snapshots={path:path.read_bytes() for path in target.rglob("config-audit-*.json")}
            self.assertEqual(len(snapshots),4)
            self.assertIn(b"SYNTHETIC-", (target/"current"/manifest["current"]["snapshot"]).read_bytes())
            with self.assertRaises(FileExistsError):
                prepare(target)
            self.assertEqual({path:path.read_bytes() for path in snapshots},snapshots)

    def test_dashboard_paths_use_existing_snapshot_bound_routes(self):
        from aruba_central.workspace_ui import tool_launcher,tool_target
        from aruba_central.workspace_catalog import TOOL_GROUPS
        from html import escape
        entries={entry[1]:entry for entry in (*WORKBENCHES,*QUICK_WORKBENCHES)}
        html=tool_launcher("/local/","config-audit-example.json")
        for label,steps in TOOL_GROUPS:
            self.assertIn(label,html)
            for step in steps:
                self.assertEqual(html.count('href="'+escape(tool_target("/local/","config-audit-example.json",entries[step]),quote=True)+'"'),1)
        self.assertEqual(html.count('data-tool-category open>'),len(TOOL_GROUPS))

    def test_specialist_tools_are_browsable_and_inventory_is_scope_specific(self):
        from aruba_central.workspace_ui import tool_launcher
        html=tool_launcher("/local/","config-audit-example.json")
        self.assertIn('aria-label="Scope health"',html)
        self.assertIn('aria-label="Configuration topology"',html)
        inventory=tool_launcher("/local/","config-audit-example.json",inventory=True)
        self.assertIn('aria-label="Review configuration topology"',inventory)
        self.assertNotIn('aria-label="Review scope health"',inventory)
        self.assertNotIn('aria-label="Review policy variants"',inventory)


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ToolboxSearchTests(unittest.TestCase):
    def test_toolbox_search_reports_results_without_spamming_composition(self):
        from playwright.sync_api import expect
        from aruba_central.workspace_ui import page, tool_launcher

        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page()
                tab.set_content(page("Overview", tool_launcher("/local/", "config-audit-example.json")))
                launcher = tab.locator("[data-tool-launcher]")
                field = launcher.locator("[data-tool-filter]")
                status = launcher.get_by_role("status")
                expect(status).to_have_count(1)
                expect(status).to_have_text("")
                status.evaluate("""el => {
                  window.resultAnnouncements=0;
                  new MutationObserver(records=>{window.resultAnnouncements+=records.length;})
                    .observe(el,{childList:true,subtree:true,characterData:true});
                }""")
                field.fill("nonexistent synthetic tool phrase")
                expect(launcher.locator("[data-tool-empty]")).to_be_visible()
                expect(status).to_have_text("No matching tools.")
                field.evaluate("""el => {
                  el.value='Scope health';
                  el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));
                }""")
                expect(status).to_have_text("No matching tools.")
                field.evaluate("""el => {
                  el.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}));
                  el.dispatchEvent(new InputEvent('input',{bubbles:true}));
                }""")
                matches = launcher.locator(".tool-card:visible").count()
                self.assertGreater(matches, 0)
                expect(status).to_have_text(f"{matches} matching tool" + ("" if matches == 1 else "s") + ".")
                self.assertEqual(tab.evaluate("window.resultAnnouncements"), 2)
                field.press("Escape")
                expect(status).to_have_text("Tool filter cleared.")
                expect(field).to_be_focused()
                self.assertEqual(tab.evaluate("window.resultAnnouncements"), 3)
            finally:
                browser.close()

    def test_specialist_search_and_reset(self):
        from aruba_central.workspace_ui import page, tool_launcher
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page()
                tab.set_content(page("Overview", tool_launcher("/local/", "config-audit-example.json")))
                field = tab.locator("[data-tool-filter]")
                card = tab.locator('.tool-card[aria-label="Scope health"]')
                self.assertTrue(card.is_visible())
                field.fill("scope health")
                self.assertTrue(card.is_visible())
                self.assertEqual(tab.locator("[data-tool-category]:visible").count(),1)
                self.assertFalse(tab.locator("[data-tool-empty]").is_visible())
                field.fill("nonexistent tool 123")
                self.assertTrue(tab.locator("[data-tool-empty]").is_visible())
                field.fill("")
                self.assertTrue(card.is_visible())
                self.assertEqual(tab.locator("[data-tool-category]:visible").count(),6)
                self.assertEqual(tab.locator(".tool-card:visible").count(),38)
            finally:
                browser.close()


class SidebarDrawerTests(unittest.TestCase):
    def test_every_drawer_tool_is_linked_from_navigation_with_a_named_jacket(self):
        from html import escape
        from aruba_central.workspace_catalog import TOOL_GROUPS, TOOL_JACKETS
        from aruba_central.workspace_ui import navigation
        self.assertEqual(list(TOOL_JACKETS), [group for group, _ in TOOL_GROUPS])
        self.assertEqual(len(set(TOOL_JACKETS.values())), len(TOOL_GROUPS))
        html = navigation("/local/", "config-audit-example.json")
        sidebar = html.split('<template id="workspace-tool-commands">')[0]
        self.assertEqual(sidebar.count("data-nav-tool"), sum(len(labels) for _, labels in TOOL_GROUPS))
        for group, labels in TOOL_GROUPS:
            self.assertIn(f'data-nav-group="{escape(group)}"', sidebar)
            for label in labels:
                self.assertEqual(sidebar.count(">" + escape(label) + "</a>"), 1)

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_open_tool_shows_its_drawer_and_closed_drawers_open_on_request(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            Path(directory, name).write_text(json.dumps(synthetic_bundle()))
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 1440, "height": 900})
                    tab.goto(root + "?" + urlencode({"snapshot": name}))
                    self.assertEqual(tab.locator("a[data-nav-tool]:visible").count(), 0)
                    drawer = tab.locator('.nav-drawer[data-nav-group="Switching and routing"]')
                    drawer.locator(".nav-group-toggle").click()
                    self.assertEqual(drawer.locator("a:visible").count(), 5)
                    with tab.expect_navigation() as opened:
                        drawer.get_by_role("link", name="VLAN lifecycle review").click()
                    self.assertEqual(opened.value.status, 200)
                    current = tab.locator("a[data-nav-tool][aria-current=true]")
                    self.assertEqual(current.count(), 1)
                    self.assertEqual(current.inner_text(), "VLAN lifecycle review")
                    self.assertTrue(current.is_visible())
                    self.assertEqual(tab.locator("main").get_attribute("data-jacket"), "aqua")
                    # Quick search lists a drawer tool once and names its drawer.
                    tab.keyboard.press("Control+k")
                    tab.locator("#command-query").fill("vlan lifecycle")
                    match = tab.locator('#command-results a[data-command-kind="tool"]')
                    self.assertEqual(match.count(), 1)
                    self.assertIn("Switching and routing", match.inner_text())
                finally:
                    browser.close()


def _png_rgba(data):
    import struct
    import zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("screenshot is not a PNG")
    offset = 8
    width = height = None
    raw = b""
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        chunk = data[offset + 8:offset + 8 + length]
        offset += 12 + length
        if kind == b"IHDR":
            width, height, depth, color, *_ = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or color not in (2, 6):
                raise AssertionError("unsupported PNG format")
        elif kind == b"IDAT":
            raw += chunk
        elif kind == b"IEND":
            break
    pixels = zlib.decompress(raw)
    stride = width * (4 if color == 6 else 3)
    rows = []
    previous = bytearray(stride)
    cursor = 0
    for _ in range(height):
        filter_type = pixels[cursor]
        cursor += 1
        row = bytearray(pixels[cursor:cursor + stride])
        cursor += stride
        bpp = 4 if color == 6 else 3
        for index in range(stride):
            left = row[index - bpp] if index >= bpp else 0
            up = previous[index]
            up_left = previous[index - bpp] if index >= bpp else 0
            if filter_type == 1:
                row[index] = (row[index] + left) & 255
            elif filter_type == 2:
                row[index] = (row[index] + up) & 255
            elif filter_type == 3:
                row[index] = (row[index] + ((left + up) // 2)) & 255
            elif filter_type == 4:
                estimate = left + up - up_left
                pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - up_left)
                nearest = left if pa <= pb and pa <= pc else up if pb <= pc else up_left
                row[index] = (row[index] + nearest) & 255
            elif filter_type != 0:
                raise AssertionError("unsupported PNG filter")
        rows.append(bytes(row))
        previous = row
    return width, height, color, rows


def _ink_pixels(png):
    width, height, color, rows = _png_rgba(png)
    channels = 4 if color == 6 else 3
    background = rows[0][:channels]
    ink = 0
    for row in rows:
        for index in range(0, len(row), channels):
            pixel = row[index:index + channels]
            if sum(abs(pixel[channel] - background[channel]) for channel in range(3)) > 40:
                ink += 1
    return ink


class ChevronPixelTests(unittest.TestCase):
    def test_select_and_summary_chevrons_paint_ink(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            Path(directory, name).write_text(json.dumps(synthetic_bundle()))
            with served(Workspace(directory)) as root, sync_playwright() as playwright:
                browser = audit_browser(playwright)
                try:
                    for theme in ("light", "dark"):
                        page = browser.new_page(viewport={"width": 1440, "height": 900})
                        page.goto(root + "assessment?snapshot=" + name, wait_until="networkidle")
                        page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
                        select = page.locator("#category")
                        box = select.bounding_box()
                        select_png = page.screenshot(clip={"x": box["x"] + box["width"] - 28, "y": box["y"] + 6, "width": 22, "height": box["height"] - 12})
                        self.assertGreater(_ink_pixels(select_png), 8, theme + " select chevron")
                        summary = page.locator(".page-intro .data-notes > summary")
                        summary_box = summary.bounding_box()
                        summary_png = page.screenshot(clip={"x": summary_box["x"], "y": summary_box["y"], "width": 16, "height": summary_box["height"]})
                        self.assertGreater(_ink_pixels(summary_png), 6, theme + " summary chevron")
                        page.close()
                finally:
                    browser.close()
