# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Browser test: every dashboard page in a real Chromium against the app and a fake node.

Fails on JavaScript errors, console errors (including Content-Security-Policy violations),
failed API calls, requests to anything but the app itself, and horizontal scrolling at
phone width. Needs the Python package `playwright` and a Chromium for it (CI installs
both); skipped otherwise. BMV_CHROMIUM may point to a Chromium binary.
"""

import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
except ImportError:            # not a dependency of the app
    sync_playwright = None

from bitcoinmonetaryview.config import Config
from bitcoinmonetaryview.scanner import Scanner
from bitcoinmonetaryview.server import make_server
from tests.demo import era_maker
from tests.mocknode import MockChain, MockNode
from tests.test_server import free_port

PHONE = 375


@unittest.skipUnless(sync_playwright, "playwright not installed")
class Dashboard(unittest.TestCase):
    LOCALE = "en-US"            # the browser's language; the dashboard follows it
    VIEWS = {  # route -> a heading only that page shows
        "#/overview": "Your node stores",
        "#/blocks": "Spam per block",
        "#/history": "Spam per month",
        "#/utxo": "How old they are",
        "#/about": "What counts as spam",
        "#/connection": "Connection test",
    }

    @classmethod
    def setUpClass(cls):
        cls.chain = MockChain()
        mk = era_maker(120)
        for _ in range(120):
            cls.chain.append(mk)
        cls.node = MockNode(cls.chain, chain_name="main")
        cls.dir = tempfile.mkdtemp()
        cls.port = free_port()
        cls.config = Config(cls.dir, cli={
            "rpc_url": cls.node.url, "rpc_user": "u", "rpc_password": "p", "port": str(cls.port),
            "dust_start_height": "0", "speed_profile": "full", "quick_pass_blocks": "20", "bloom_mb": "8"}, env={})
        cls.scanner = Scanner(cls.config)
        cls.srv = make_server(cls.config, cls.scanner)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.scanner.start()
        t = time.time()
        while not (cls.scanner.status.get("phase") == "live" and cls.scanner.status.get("tip") == 119):
            if time.time() - t > 120:
                raise RuntimeError(f"scan did not finish: {cls.scanner.status.snapshot()}")
            time.sleep(0.2)
        cls.pw = sync_playwright().start()
        exe = os.environ.get("BMV_CHROMIUM")
        cls.browser = cls.pw.chromium.launch(executable_path=exe) if exe else cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.scanner.stop()
        cls.scanner.join(15)
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.node.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def open(self, **ctx):
        """A fresh page that records every problem in self.problems."""
        self.problems = []
        context = self.browser.new_context(locale=self.LOCALE, **ctx)
        self.addCleanup(context.close)
        page = context.new_page()
        base = f"http://127.0.0.1:{self.port}"
        page.on("pageerror", lambda e: self.problems.append(f"JavaScript error: {e}"))
        page.on("console", lambda m: m.type == "error" and self.problems.append(f"console error: {m.text}"))
        page.on("requestfailed", lambda r: self.problems.append(f"request failed: {r.url}"))

        def response(r):
            if r.status >= 400:
                self.problems.append(f"HTTP {r.status}: {r.url}")
        page.on("response", response)

        def request(r):
            if not r.url.startswith(base + "/"):
                self.problems.append(f"request outside the app: {r.url}")
        page.on("request", request)
        page.goto(base + "/")
        page.wait_for_selector(".tabs a[aria-current=page]")
        return page

    def visit(self, page, route, heading):
        page.evaluate("r => { location.hash = r }", route)
        page.locator("#main").get_by_text(heading, exact=False).first.wait_for(timeout=15000)
        page.wait_for_load_state("networkidle")
        main = page.inner_text("#main")
        self.assertNotIn(": HTTP ", main, f"{route} shows a failed API call")

    SCANNING = {   # a status as the full history scan reports it, for pages served by a finished scan
        "phase": "full", "phase_label": "Full history scan", "height": 60, "tip": 119, "progress": 42.5,
        "detail": "Analysing block 60 (2019-11-02) — 1.12 MB, 24 txs, 3.1 % spam",
        "bytes_per_s": 1.4e6, "blocks_per_s": 3.2, "eta_seconds": 5400, "total_bytes_estimate": 1e9,
    }

    def force_status(self, page, **fields):
        """Serve /api/status with these fields replaced (the scanner itself is left alone)."""
        def handle(route):
            response = route.fetch()
            data = response.json()
            data.update(fields)
            route.fulfill(response=response, json=data)
        page.route("**/api/status", handle)

    def fixed_header(self, page):
        """Pixels at the top of the screen that stay put while the page scrolls (top bar and status line)."""
        return page.evaluate("""() => {
            const bottom = (q) => document.querySelector(q).getBoundingClientRect().bottom;
            const before = [bottom('.topbar'), bottom('.statusbar')];
            window.scrollTo(0, document.documentElement.scrollHeight / 2);
            const after = [bottom('.topbar'), bottom('.statusbar')];
            window.scrollTo(0, 0);
            return { before, after, scrolled: document.documentElement.scrollHeight > innerHeight };
        }""")

    def test_live_status_is_one_line(self):
        """Up to date, the status strip is one line at every width; in any other phase it shows its figures."""
        for width in (390, 1440):
            page = self.open(viewport={"width": width, "height": 844}, is_mobile=width < 720, has_touch=width < 720)
            self.visit(page, "#/overview", self.VIEWS["#/overview"])
            page.wait_for_selector("#phase-pill[data-tone=live]")
            with self.subTest(width=width, phase="live"):
                self.assertTrue(page.locator("#status-metrics").is_hidden(), "figures shown while up to date")
                self.assertTrue(page.locator("#progress").is_hidden(), "progress bar shown while up to date")
                self.assertIn("119", page.inner_text("#phase-pill"), "the live line names the block")
                self.assertLess(page.evaluate("document.querySelector('.statusbar').offsetHeight"), 60)
            self.force_status(page, **self.SCANNING)
            page.wait_for_selector("#phase-pill[data-tone=busy]")
            with self.subTest(width=width, phase="full"):
                self.assertTrue(page.locator("#status-metrics").is_visible())
                self.assertTrue(page.locator("#progress").is_visible())
                self.assertEqual(page.locator("#status-metrics dd").count(), 5)
            self.assertEqual(self.problems, [])

    def test_phone_header_stays_on_screen(self):
        """Phones keep the brand, the tabs and the status line on screen; the figures of a running scan
        scroll away. Low screens (a phone held sideways) keep the header in the page flow."""
        page = self.open(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        self.visit(page, "#/about", self.VIEWS["#/about"])
        page.wait_for_selector("#phase-pill[data-tone=live]")
        h = self.fixed_header(page)
        self.assertTrue(h["scrolled"])
        self.assertEqual(h["before"], h["after"], "header scrolled away while live")
        self.assertLessEqual(h["after"][1], 155, "fixed header too tall while live")
        self.force_status(page, **self.SCANNING)
        page.wait_for_selector("#phase-pill[data-tone=busy]")
        h = self.fixed_header(page)
        self.assertEqual(h["before"], h["after"], "header scrolled away while scanning")
        self.assertLessEqual(h["after"][1], 175, "fixed header too tall while scanning")
        moved = page.evaluate("""() => {
            const m = document.querySelector('#status-metrics'), top = m.getBoundingClientRect().top;
            window.scrollTo(0, 400);
            const r = top - m.getBoundingClientRect().top;
            window.scrollTo(0, 0);
            return r;
        }""")
        self.assertGreater(moved, 300, "the scan figures should scroll with the page")
        self.assertEqual(self.problems, [])
        # sideways: the header takes too much of a low screen, so it scrolls with the page
        page = self.open(viewport={"width": 844, "height": 390}, is_mobile=True, has_touch=True)
        self.visit(page, "#/about", self.VIEWS["#/about"])
        h = self.fixed_header(page)
        self.assertLess(h["after"][1], 0, "header fixed on a low screen")
        self.assertEqual(self.problems, [])

    def test_blocks_table_on_a_phone(self):
        """16 rows at a time; the Height column stays while the others scroll, with a fade while more is hidden."""
        page = self.open(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        self.visit(page, "#/blocks", self.VIEWS["#/blocks"])
        rows = page.locator(".blocks-table tbody tr")
        rows.first.wait_for(timeout=15000)
        self.assertEqual(rows.count(), 16)
        wrap = page.locator(".blocks-table .table-wrap")
        self.assertIn("more-right", page.get_attribute(".blocks-table", "class"))
        left = page.evaluate("() => document.querySelector('.blocks-table tbody td').getBoundingClientRect().left")
        wrap.evaluate("w => { w.scrollLeft = 300; w.dispatchEvent(new Event('scroll')); }")
        self.assertAlmostEqual(left, page.evaluate(
            "() => document.querySelector('.blocks-table tbody td').getBoundingClientRect().left"), delta=1,
            msg="Height column moved with the table")
        wrap.evaluate("w => { w.scrollLeft = w.scrollWidth; w.dispatchEvent(new Event('scroll')); }")
        page.wait_for_selector(".blocks-table:not(.more-right)")
        page.locator(".blocks-table + .btn, .blocks-table ~ .btn").first.click()
        page.wait_for_function("() => document.querySelectorAll('.blocks-table tbody tr').length === 32", timeout=15000)
        self.assertEqual(self.problems, [])

    def test_history_charts_before_the_custom_range(self):
        page = self.open(viewport={"width": 1400, "height": 900})
        self.visit(page, "#/history", self.VIEWS["#/history"])
        page.locator(".period-result > *").first.wait_for(timeout=15000)
        self.assertTrue(page.evaluate("""() => {
            const range = document.querySelector('.period-result').closest('.card');
            const charts = [...document.querySelectorAll('main .chart')];
            return charts.length === 3 && charts.every(c => c.compareDocumentPosition(range) & Node.DOCUMENT_POSITION_FOLLOWING);
        }"""), "the three charts come before the custom range")
        self.assertEqual(self.problems, [])

    def test_table_toggles(self):
        """The carrier card's legend already lists its figures, so it has no table; the charts keep theirs."""
        page = self.open(viewport={"width": 1400, "height": 900})
        self.visit(page, "#/overview", self.VIEWS["#/overview"])
        self.assertEqual(page.locator(".donut-wrap").count(), 1)
        self.assertEqual(page.evaluate("document.querySelector('.donut-wrap').closest('.card')"
                                       ".querySelectorAll('.toggle-table').length"), 0)
        self.visit(page, "#/blocks", self.VIEWS["#/blocks"])
        page.locator(".card .toggle-table").first.wait_for(timeout=15000)
        self.visit(page, "#/history", self.VIEWS["#/history"])
        page.locator(".card .toggle-table").first.wait_for(timeout=15000)
        self.assertEqual(self.problems, [])

    def test_every_page_without_errors(self):
        page = self.open(viewport={"width": 1400, "height": 900})
        for route, heading in self.VIEWS.items():
            with self.subTest(route):
                self.visit(page, route, heading)
        # block detail dialog, opened from the blocks page like a user would
        self.visit(page, "#/blocks", self.VIEWS["#/blocks"])
        page.evaluate("location.hash = '#/block/100'")
        page.locator("#dialog[open]").wait_for(timeout=15000)
        self.assertIn("100", page.inner_text("#dialog"))
        page.keyboard.press("Escape")
        # theme toggle
        before = page.evaluate("document.documentElement.dataset.theme || ''")
        page.click("#theme-toggle")
        self.assertNotEqual(before, page.evaluate("document.documentElement.dataset.theme || ''"))
        self.assertEqual(self.problems, [])

    def test_phone_and_tablet_width_have_no_horizontal_scroll(self):
        for width, mobile in ((PHONE, True), (820, True)):
            page = self.open(viewport={"width": width, "height": 800}, is_mobile=mobile, has_touch=mobile)
            for route, heading in self.VIEWS.items():
                with self.subTest(width=width, route=route):
                    self.visit(page, route, heading)
                    # a phone widens its layout to fit too-wide content, so compare with the screen width
                    overflow = page.evaluate("document.documentElement.scrollWidth") - width
                    self.assertLessEqual(overflow, 0, f"{route} scrolls sideways by {overflow}px at {width}px")
            self.assertEqual(self.problems, [])

    def test_layout_is_the_same_on_every_page(self):
        """A short page without a scrollbar must not shift the centred layout (headless Chromium
        hides scrollbars by default, so this needs a browser that shows them)."""
        exe = os.environ.get("BMV_CHROMIUM")
        browser = self.pw.chromium.launch(executable_path=exe, ignore_default_args=["--hide-scrollbars"])
        self.addCleanup(browser.close)
        saved, self.browser = self.browser, browser
        try:
            page = self.open(viewport={"width": 1400, "height": 900})
        finally:
            self.browser = saved
        spots, scrolls, widths = {}, set(), {}
        for route, heading in self.VIEWS.items():
            self.visit(page, route, heading)
            spots[route] = page.evaluate("[...document.querySelectorAll('.brand, .tabs, #theme-toggle, main')]"
                                         ".map(e => Math.round(e.getBoundingClientRect().left * 10) / 10)")
            scrolls.add(page.evaluate("document.documentElement.scrollHeight > innerHeight"))
            widths[route] = page.evaluate("document.querySelector('main .card').getBoundingClientRect().width")
        self.assertEqual(scrolls, {True, False}, "needs pages with and without a scrollbar")
        self.assertEqual(len(set(map(tuple, spots.values()))), 1, spots)
        self.assertEqual(widths["#/about"], widths["#/blocks"], "the About text uses the full width like other pages")
        self.assertEqual(self.problems, [])

    def test_language(self):
        page = self.open(viewport={"width": 1400, "height": 900})
        lang = self.LOCALE[:2]
        self.assertEqual(page.evaluate("document.documentElement.lang"), lang)
        self.assertEqual(page.inner_text("#lang-toggle").lower(), lang)
        # a translation invites corrections in the footer; English needs none
        self.assertEqual(page.locator("#footer-lang a").count(), 0 if lang == "en" else 1)
        page.click("#lang-toggle")
        items = page.locator("#lang-menu button")
        self.assertEqual(items.all_inner_texts(), ["English", "Deutsch", "Español", "Français", "Polski"])
        self.assertEqual(page.locator("#lang-menu button[aria-checked=true]").get_attribute("lang"), lang)
        page.keyboard.press("Escape")
        self.assertTrue(page.locator("#lang-menu").is_hidden())
        other = "de" if lang == "en" else "en"
        page.click("#lang-toggle")
        page.click(f"#lang-menu button[lang={other}]")      # remembers the choice and reloads
        page.wait_for_selector(f"html[lang={other}]")      # (wait_for_function needs eval, which the CSP forbids)
        page.wait_for_selector(".tabs a[aria-current=page]")
        self.assertEqual(page.inner_text(".tabs a[data-view=overview]"), "Übersicht" if other == "de" else "Overview")
        self.assertEqual(self.problems, [])

    def test_tabs_reachable_at_every_width(self):
        """Wide screens show every tab; narrower ones put the tabs in a row you can swipe, with the
        current tab scrolled into view (a tablet once hid 'Connection' with no way to see it)."""
        for width in (1400, 1201, 1200, 820, PHONE):
            page = self.open(viewport={"width": width, "height": 900}, is_mobile=width < 1000, has_touch=width < 1000)
            if width > 1200:
                self.assertLessEqual(page.evaluate("(t => t.scrollWidth - t.clientWidth)(document.querySelector('.tabs'))"), 0,
                                     f"tabs cut off at {width}px")
            for route, heading in self.VIEWS.items():
                with self.subTest(width=width, route=route):
                    self.visit(page, route, heading)
                    box = page.evaluate("(() => { const t = document.querySelector('.tabs').getBoundingClientRect(), "
                                        "a = document.querySelector('.tabs a[aria-current=page]').getBoundingClientRect(); "
                                        "return [a.left - t.left, t.right - a.right]; })()")
                    self.assertGreaterEqual(min(box), -1, f"current tab not fully visible at {width}px")
            self.assertEqual(self.problems, [])

    def test_biggest_spam_month_opens_as_custom_range(self):
        page = self.open(viewport={"width": 1400, "height": 900})
        self.visit(page, "#/overview", self.VIEWS["#/overview"])
        link = page.locator('a.kpi-link[href^="#/history/"]')
        link.wait_for(timeout=15000)
        month = link.get_attribute("href").rsplit("/", 1)[1]
        link.click()
        page.locator("#main").get_by_text(self.VIEWS["#/history"], exact=False).first.wait_for(timeout=15000)
        page.wait_for_load_state("networkidle")
        self.assertEqual(page.evaluate("location.hash"), "#/history")
        dates = page.locator(".period-inputs input")
        self.assertEqual(dates.nth(0).input_value(), month + "-01")
        self.assertTrue(dates.nth(1).input_value().startswith(month + "-"))
        page.locator(".period-result .period-kpis").wait_for(timeout=15000)
        self.assert_range_in_view(page, "desktop")
        # on a phone the header and status line stay on screen too
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("m => { window.scrollTo(0, 0); location.hash = '#/history/' + m; }", month)
        page.wait_for_function("() => location.hash === '#/history'", timeout=15000)
        page.locator(".period-result .period-kpis").wait_for(timeout=15000)
        self.assert_range_in_view(page, "phone")
        self.assertEqual(self.problems, [])

    def assert_range_in_view(self, page, where):
        """The range card is scrolled to just below the fixed header and status line, or as far as the page
        goes, with its result on screen. The page scrolls only once the charts are drawn too, which can be
        after the range figures appear, so wait for the position rather than for an event."""
        js = """() => {
            const card = document.querySelector('.period-result').closest('.card').getBoundingClientRect();
            const result = document.querySelector('.period-result').getBoundingClientRect();
            const bar = document.querySelector('.statusbar').getBoundingClientRect().bottom;
            const end = Math.abs(scrollY + innerHeight - document.documentElement.scrollHeight) < 2;
            return { top: card.top, bar, end, result: result.top, height: innerHeight, y: scrollY };
        }"""
        ok = ("(p => p.top >= p.bar - 1 && (p.top < p.bar + 60 || p.end) && p.result < p.height && p.y > 0)"
              f"(({js})())")
        try:
            page.wait_for_function(f"() => {ok}", timeout=30000)
        except PlaywrightTimeout:
            self.fail(f"{where}: range card not scrolled below the header: {page.evaluate(js)}")

    def test_installable_as_app(self):
        """The manifest and its icons load, and Chromium offers to install the dashboard as an app."""
        page = self.open(viewport={"width": 1400, "height": 900})
        manifest = page.evaluate("""async () => {
            const r = await fetch(document.querySelector('link[rel=manifest]').href, { credentials: 'include' });
            return { type: r.headers.get('content-type'), body: await r.json() };
        }""")
        self.assertEqual(manifest["type"], "application/manifest+json")
        self.assertEqual(manifest["body"]["display"], "standalone")
        for icon in manifest["body"]["icons"]:
            ok = page.evaluate("src => new Promise(r => { const i = new Image(); i.onload = () => r(i.naturalWidth > 0); "
                               "i.onerror = () => r(false); i.src = src; })", icon["src"])
            self.assertTrue(ok, icon["src"])
        cdp = page.context.new_cdp_session(page)
        errors = cdp.send("Page.getInstallabilityErrors")["installabilityErrors"]
        self.assertEqual(errors, [])
        self.assertEqual(self.problems, [])

    def test_reloads_once_after_an_update(self):
        """An open page (or installed app) reloads itself when the server reports a new version."""
        page = self.open(viewport={"width": 1400, "height": 900})
        page.evaluate("window.__marker = 1")
        old = self.scanner.status.get("version")
        self.addCleanup(self.scanner.status.set, version=old)
        self.scanner.status.set(version=old + "-update")
        page.wait_for_function("() => window.__marker === undefined", timeout=15000)
        page.wait_for_selector(".tabs a[aria-current=page]")
        page.evaluate("window.__marker = 2")
        page.wait_for_timeout(5000)                      # two more status polls: no second reload
        self.assertEqual(page.evaluate("window.__marker"), 2)
        self.assertEqual(self.problems, [])

    def test_api_reachable(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health", timeout=5) as r:
            self.assertEqual(r.status, 200)


class DashboardGerman(Dashboard):
    """The same checks in every language: translations are longer than English, and every page must still fit."""
    LOCALE = "de-DE"
    VIEWS = {
        "#/overview": "Dein Node speichert",
        "#/blocks": "Spam pro Block",
        "#/history": "Spam pro Monat",
        "#/utxo": "Wie alt sie sind",
        "#/about": "Was als Spam zählt",
        "#/connection": "Verbindungstest",
    }


class DashboardSpanish(Dashboard):
    LOCALE = "es-ES"
    VIEWS = {
        "#/overview": "Tu nodo almacena",
        "#/blocks": "Spam por bloque",
        "#/history": "Spam por mes",
        "#/utxo": "Qué antigüedad tienen",
        "#/about": "Qué cuenta como spam",
        "#/connection": "Prueba de conexión",
    }


class DashboardFrench(Dashboard):
    LOCALE = "fr-FR"
    VIEWS = {
        "#/overview": "Votre nœud stocke",
        "#/blocks": "Spam par bloc",
        "#/history": "Spam par mois",
        "#/utxo": "Leur ancienneté",
        "#/about": "Ce qui compte comme spam",
        "#/connection": "Test de connexion",
    }


class DashboardPolish(Dashboard):
    LOCALE = "pl-PL"
    VIEWS = {
        "#/overview": "Twój węzeł przechowuje",
        "#/blocks": "Spam na blok",
        "#/history": "Spam na miesiąc",
        "#/utxo": "Ile mają lat",
        "#/about": "Co liczy się jako spam",
        "#/connection": "Test połączenia",
    }


if __name__ == "__main__":
    unittest.main()
