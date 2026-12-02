"""Keyboard navigation and shared theme contrast checks on real browser engines."""
import unittest
from aruba_central.workspace_ui import page,intro,navigation
from test_toolbox_visual_audit import audit_browser
from test_management_workbench_browser import sync_playwright


@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class NavigationAccessibilityTests(unittest.TestCase):
    def test_mobile_modal_focus_and_skip_link(self):
        html=page("Overview",intro("Overview")+'<section><h2>Review</h2><label>Notes<textarea></textarea></label><button>Review evidence</button></section>',navigation("/local/","config-audit-example.json"))
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(html)
                tab.keyboard.press("Tab")
                self.assertEqual(tab.evaluate("document.activeElement.className"),"skip-link")
                tab.keyboard.press("Enter")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"main-content")
                menu=tab.locator("#workspace-menu")
                menu.click()
                drawer=tab.get_by_role("dialog",name="Workspace navigation")
                self.assertEqual(drawer.get_attribute("aria-modal"),"true")
                self.assertTrue(tab.locator(".app-body").evaluate("el=>el.inert"))
                self.assertTrue(tab.locator(".skip-link").evaluate("el=>el.inert"))
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Shift+Tab")
                self.assertTrue(drawer.evaluate("el=>el.contains(document.activeElement)"))
                self.assertNotEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Tab")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Escape")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-menu")
                self.assertFalse(tab.locator(".skip-link").evaluate("el=>el.inert"))
                self.assertEqual(drawer.count(),0)
                tab.set_viewport_size({"width":1440,"height":900})
                tab.wait_for_function("!matchMedia('(max-width:820px)').matches")
                self.assertEqual(tab.locator("#workspace-sidebar").get_attribute("role"),None)
            finally:
                browser.close()

    def test_shared_theme_contrast(self):
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page()
                tab.set_content(page("Overview",intro("Overview")))
                for theme in ("light","dark"):
                    tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                    ratios=tab.evaluate("""() => {
                        const css=getComputedStyle(document.documentElement);
                        const rgb=s=>{let hex=s.trim().replace('#','');if(hex.length===3)hex=[...hex].map(v=>v+v).join('');if(!/^[0-9a-f]{6}$/i.test(hex))throw Error('Invalid RGB token: '+s);return hex.match(/../g).map(v=>parseInt(v,16)/255);};
                        const luminance=s=>rgb(s).map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
                        const color=s=>s.startsWith('--')?css.getPropertyValue(s):s;
                        const pairs=[['--text','--surface',4.5],['--text','--bg',4.5],['--muted','--surface',4.5],['--muted','--bg',4.5],['--accent','--surface',4.5],['--accent','--soft',4.5],['--green','--green-bg',4.5],['--warn','--warn-bg',4.5],['#ffffff','--primary',4.5],['--control-line','--surface',3],['--control-line','--bg',3],['--nav-text','--nav',4.5],['--nav-muted','--nav',4.5]];
                        return pairs.map(([fg,bg,min])=>{const a=luminance(color(fg)),b=luminance(color(bg));return {fg,bg,min,ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};});
                    }""")
                    for pair in ratios:
                        self.assertGreaterEqual(pair["ratio"],pair["min"],(theme,pair))
            finally:
                browser.close()
