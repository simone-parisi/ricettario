import functools
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import expect

from generator.__main__ import ROOT, build, config_for, load_collection

BASE = "/cookbook-preview/"


@pytest.fixture(scope="module")
def server(tmp_path_factory, sample_root):
    root = tmp_path_factory.mktemp("www")
    out = root / BASE.strip("/")
    out.mkdir()
    config = config_for(ROOT, BASE)
    recipes = load_collection(sample_root, config)
    build(sample_root, out, config, recipes)
    offline = threading.Event()

    class PreviewHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            if offline.is_set():
                self.close_connection = True
                return
            # Worker revisions can share a one-second Last-Modified timestamp.
            if self.path.endswith("/sw.js"):
                del self.headers["If-Modified-Since"]
            super().do_GET()

    handler = functools.partial(PreviewHandler, directory=root)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{http.server_port}", out, offline
        http.shutdown()
        thread.join()


def test_filters_favourites_and_mobile(page, server):
    origin, _, _ = server
    page.set_viewport_size({"width": 375, "height": 780})
    page.goto(origin + BASE + "en/")
    visible = page.locator(".recipe-row:visible")
    expect(visible).to_have_count(3)
    page.locator("#search").fill("caffe")
    expect(visible).to_have_count(1)
    expect(visible.first).to_contain_text("Crostini al caffè")
    page.locator("#search").fill("basil")
    expect(visible.first).to_contain_text("Tomato bruschetta")
    page.locator("#search").fill("")
    page.locator("#category").select_option("Starters")
    expect(visible).to_have_count(2)
    page.locator("#tag").select_option("garlic")
    expect(visible).to_have_count(1)
    visible.first.locator("[data-favourite]").click()
    page.reload()
    page.locator("#only-favourites").check()
    expect(visible).to_have_count(1)
    expect(visible.first).to_contain_text("Garlic bruschetta")
    page.locator("#only-favourites").uncheck()
    expect(page.locator("#sort")).to_have_count(0)
    expect(visible.last).to_contain_text("Tomato bruschetta")
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")


def test_servings_reference_conversion_and_language(page, server):
    origin, _, _ = server
    page.goto(origin + BASE + "en/crostini/")
    bread = page.locator('[data-list-quantity="0"], [data-quantity="0"]')
    page.locator('[data-delta="1"]').click()
    expect(page.locator("#servings")).to_have_value("9")
    page.locator("#servings").fill("16")
    expect(bread.first).to_have_text("1 kg")
    page.locator("#servings").fill("8")
    expect(bread.last).to_have_text("500 g")
    page.locator("summary").click()
    page.locator("#reference").select_option(label="bread")
    page.locator("#reference-unit").select_option("kg")
    page.locator("#available").fill("0.75")
    page.locator("#apply").click()
    expect(bread.first).to_have_text("750 g")
    expect(bread.last).to_have_text("750 g")
    expect(page.locator(".ingredients li").filter(has_text="water")).to_contain_text("2 L")
    page.get_by_role("link", name="Italiano").click()
    expect(page.locator("#servings")).to_have_value("12")
    expect(bread.last).to_have_text("750 g")
    page.goto(origin + BASE + "it/bruschetta-aglio/")
    page.locator('[data-factor="1.5"]').click()
    expect(page.locator(".ingredients li").filter(has_text="aglio")).to_contain_text("1 ½–3")
    expect(page.locator(".method")).to_contain_text("220 °C")
    page.goto(origin + BASE + "en/bruschetta-aglio/")
    page.locator("#servings").fill("1")
    expect(page.locator(".ingredients li").filter(has_text="slices of bread")).to_contain_text("1 ½")
    expect(page.locator(".method")).to_contain_text("8 min")


def test_offline_navigation_and_browser_language(browser, server):
    origin, _, offline = server
    context = browser.new_context(locale="en-GB")
    try:
        page = context.new_page()
        page.goto(origin + BASE)
        expect(page).to_have_url(origin + BASE + "en/")
        expect(page.locator("#offline")).to_have_attribute("data-ready", "true", timeout=25000)
        offline.set()
        page.get_by_role("link", name="Crostini al caffè").click()
        expect(page.locator("h1")).to_have_text("Crostini al caffè")
        page.locator('[data-delta="1"]').click()
        page.get_by_role("link", name="Italiano").click()
        expect(page.locator("#servings")).to_have_value("9")
        page.goto(origin + BASE)
        expect(page).to_have_url(origin + BASE + "it/")
    finally:
        offline.clear()
        context.close()


def test_failed_update_retains_cache_then_activates(page, context, server):
    origin, out, offline = server
    url = origin + BASE + "en/"
    page.goto(url)
    expect(page.locator("#offline")).to_have_attribute("data-ready", "true", timeout=25000)
    worker = out / "sw.js"
    original = worker.read_text()
    cache = re.search(r"const cacheName = prefix \+ '([^']+)'", original)[1]
    unrelated = "another-app:keep"
    page.evaluate("(name) => caches.open(name).then(() => true)", unrelated)
    install = """async () => {
      const registration = await navigator.serviceWorker.getRegistration();
      await registration.update();
      const worker = registration.installing || registration.waiting;
      if (!worker || ['redundant', 'installed'].includes(worker.state)) return worker?.state;
      return new Promise(resolve => worker.addEventListener('statechange', () => {
        if (['redundant', 'installed'].includes(worker.state)) resolve(worker.state);
      }));
    }"""
    try:
        worker.write_text(original.replace(cache, "failed-test").replace('"en/crostini/"', '"missing/"'))
        assert page.evaluate(install) == "redundant"
        offline.set()
        page.goto(origin + BASE + "en/crostini/")
        expect(page.locator("h1")).to_have_text("Crostini al caffè")
        offline.clear()
        worker.write_text(original.replace(cache, "working-test"))
        assert page.evaluate(install) == "installed"
        page.close()
        replacement = context.new_page()
        replacement.goto(origin)
        replacement.wait_for_function(
            "async () => (await caches.keys()).some(key => key.endsWith(':working-test'))"
            " && !(await caches.keys()).some(key => key.endsWith(':" + cache + "'))"
        )
        replacement.goto(url)
        expect(replacement.locator("#offline")).to_have_attribute("data-ready", "true")
        assert unrelated in replacement.evaluate("caches.keys()")
    finally:
        offline.clear()
        worker.write_text(original)


def test_fractional_servings(page, server):
    origin, _, _ = server
    page.goto(origin + BASE + "it/bruschetta-aglio/")
    expect(page.locator("#print-text")).to_have_count(0)
    servings = page.locator("#servings")
    for delta, result in [("-1", "4"), ("1", "5")]:
        servings.fill("4.2")
        page.locator(f'[data-delta="{delta}"]').click()
        expect(servings).to_have_value(result)
    page.locator("summary").click()
    page.locator("#reference").select_option(label="olio extravergine d’oliva")
    page.locator("#available").fill("34")
    page.locator("#apply").click()
    expect(servings).to_have_value("4.53")
    for selector in [".ingredients", ".method"]:
        expect(page.locator(selector)).to_contain_text("2,3")
        expect(page.locator(selector)).to_contain_text("907 g")


def test_demo_timer_and_print(page, server):
    origin, _, _ = server
    page.goto(origin + BASE + "it/bruschetta-prova/")
    expect(page.locator("#offline")).to_have_attribute("data-ready", "true", timeout=25000)
    page.evaluate("""() => {
        window.plays = [];
        const start = AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start = function(time) {
            window.plays.push(time);
            return start.call(this, time);
        };
    }""")
    page.clock.install()
    page.locator(".timer").click()
    expect(page.locator(".timer")).to_have_text("0:10")
    page.clock.fast_forward(10500)
    expect(page.locator(".timer-status")).to_have_text("Tempo scaduto")
    stop = page.get_by_role("button", name="Ferma suono")
    expect(stop).to_be_visible()
    times = page.evaluate("window.plays")
    assert len(times) == 3
    assert [time - times[0] for time in times] == pytest.approx([0, 5, 10])
    page.get_by_role("button", name="Disattiva audio timer").click()
    expect(stop).to_be_hidden()
    page.locator(".timer").click()
    page.clock.fast_forward(10500)
    expect(page.locator(".timer-status")).to_have_text("Tempo scaduto")
    assert page.evaluate("window.plays") == times
    page.reload()
    expect(page.get_by_role("button", name="Attiva audio timer")).to_be_visible()
    page.evaluate("window.print = () => {}")
    for button, visible in [("#print-text", False), ("#print", True)]:
        page.locator(button).click()
        page.emulate_media(media="print")
        assert page.locator("article .photo").is_visible() == visible
        page.evaluate("window.dispatchEvent(new Event('afterprint'))")
        page.emulate_media(media="screen")
        expect(page.locator("article .photo")).to_be_visible()


@pytest.mark.parametrize(("locale", "initial"), [("it-CH", "it"), ("fr-FR", "en")])
def test_language_and_theme(browser, server, locale, initial):
    origin, _, _ = server
    with browser.new_context(locale=locale, color_scheme="dark") as context:
        page = context.new_page()
        page.goto(origin + BASE)
        expect(page).to_have_url(origin + BASE + initial + "/")
        root = page.locator("html")
        expect(root).to_have_attribute("data-theme", "dark")
        expect(page.locator(".brand")).to_have_css("background-image", re.compile(".*night.webp.*"))
        page.emulate_media(color_scheme="light")
        expect(root).to_have_attribute("data-theme", "light")
        page.locator("#theme").press("Enter")
        expect(root).to_have_attribute("data-theme", "dark")
        page.locator(".language").click()
        other = "it" if initial == "en" else "en"
        expect(page).to_have_url(origin + BASE + other + "/")
        expect(root).to_have_attribute("data-theme", "dark")
        page.goto(origin + BASE)
        expect(page).to_have_url(origin + BASE + other + "/")


@pytest.mark.parametrize(("lang", "label"), [("it", "Tieni acceso"), ("en", "Keep awake")])
def test_wake_button(page, server, lang, label):
    origin, _, _ = server
    page.set_viewport_size({"width": 320, "height": 640})
    page.add_init_script("""Object.defineProperty(navigator, 'wakeLock', {value: {
        async request(type) {
            window.lockType = type;
            return { released: false, async release() { this.released = true; window.lockType = null; } };
        }
    }})""")
    page.goto(origin + BASE + lang + "/")
    expect(page.locator("#wake")).to_have_count(0)
    page.goto(origin + BASE + lang + "/bruschetta-aglio/")
    wake = page.get_by_role("button", name=label)
    expect(wake).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".wake-sun")).to_be_hidden()
    assert page.locator(".preferences > *").evaluate_all("""items =>
        items.length === 4 && items.every(item => {
            const box = item.getBoundingClientRect();
            return box.left >= 0 && box.right <= innerWidth &&
                box.top === items[0].getBoundingClientRect().top;
        })""")
    wake.press("Enter")
    expect(page.locator(".wake-sun")).to_be_visible()
    assert page.evaluate("window.lockType") == "screen"
    wake.click()
    assert page.evaluate("window.lockType") is None
    wake.click()
    page.reload()
    expect(wake).to_have_attribute("aria-pressed", "false")
