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
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES
from test_group_review import group_fixture
from test_wireless_review import fixture as wireless_fixture
from test_routing_review import fixture as routing_fixture
from test_nac_policy_review import policy_fixture
from test_management_workbench_browser import served, sync_playwright


def synthetic_bundle():
    bundle = group_fixture()
    bundle["results"]["CAMPUS_AP"] = wireless_fixture()["results"]["CAMPUS_AP"]
    # Add positive routing evidence to an existing synthetic switch.
    for module in ("vlan-interfaces", "vrfs", "bgp"):
        source = routing_fixture()["results"]["ACCESS_SWITCH"]["modules"][module]
        source["scope_results"][0]["scope"] = "3"
        bundle["results"]["ACCESS_SWITCH"]["modules"][module] = source
    bundle["nac_configuration"] = policy_fixture()["nac_configuration"]
    bundle["library"]["modules"]["roles"] = {"status": "list_parsed", "count_confirmed": True,
        "profiles": {"employee": {"name": "employee"}, "other": {"name": "other"}}}
    return bundle


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ToolboxVisualAudit(unittest.TestCase):
    def test_primary_and_specialist_routes_at_desktop_and_mobile_widths(self):
        name = "config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(synthetic_bundle()))
            workspace = Workspace(directory)
            entries = []
            for _, group in NAVIGATION:
                entries.extend(group)
            entries.extend(WORKBENCHES)
            preview = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
            output = Path(preview)/"toolbox-audit" if preview else None
            if output:
                output.mkdir(parents=True, exist_ok=True)
            results = []
            with served(workspace) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                                             args=["--no-sandbox"])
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
                            heading = tab.locator("main h1").inner_text()
                            entry = {"tool":label,"heading":heading,"viewports":[]}
                            slug = str(index+1).zfill(2)+"-"+ "".join(c.lower() if c.isalnum() else "-" for c in label)
                            for width, height, theme in ((1440,900,"light"),(390,844,"light"),(1440,900,"dark")):
                                tab.set_viewport_size({"width":width,"height":height})
                                tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                                tab.evaluate("window.scrollTo(0,0)")
                                metrics = tab.evaluate("""() => {
                                    const main=document.querySelector('main');
                                    const visible=e=>e.getClientRects().length>0 && getComputedStyle(e).visibility!=='hidden';
                                    const prose=[...main.querySelectorAll('p')].filter(e=>visible(e)&&!e.closest('template'));
                                    return {width:document.documentElement.scrollWidth,
                                        headings:[...main.querySelectorAll('h2')].filter(visible).length,
                                        visible_words:main.innerText.trim().split(/\s+/).filter(Boolean).length,
                                        prose_words:prose.reduce((n,e)=>n+e.innerText.trim().split(/\s+/).filter(Boolean).length,0),
                                        first_table_y:main.querySelector('table')?.getBoundingClientRect().top??null,
                                        overflow_candidates:[...main.querySelectorAll('*')].filter(e=>visible(e)&&!e.closest('.table-scroll,template')&&e.getBoundingClientRect().right>window.innerWidth+2).slice(0,8).map(e=>({tag:e.tagName,cls:e.className,width:Math.round(e.getBoundingClientRect().width)}))};
                                }""")
                                entry["viewports"].append({"width":width,"height":height,"theme":theme,**metrics})
                                if output:
                                    tab.screenshot(path=str(output/(slug+"-"+str(width)+"-"+theme+".png")),animations="disabled")
                                self.assertLessEqual(metrics["width"],width+2, str(metrics["overflow_candidates"]))
                            self.assertEqual(errors,[])
                            results.append(entry)
                finally:
                    browser.close()
                    if output:
                        (output/"layout-audit.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
