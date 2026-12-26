"""Local Chromium acceptance test. Run explicitly with Playwright and system Chromium."""

import argparse
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageColor
from playwright.sync_api import sync_playwright

from tests.artwork.fixtures import COLORS, MARKS, entry
from tools.artwork.serve import Handler, server
from tools.artwork.storage import Local
from tools.artwork.sync import sync

ORIGIN = "http://127.0.0.1:5191"


class Observe(Handler):
    mode = ""
    gets = Counter()

    def log_message(self, *args):
        pass

    def send_header(self, name, value):
        if (
            name == "Access-Control-Allow-Origin"
            and self.mode == "cors"
            and self.path.endswith(".webp")
        ):
            return
        super().send_header(name, value)

    def do_GET(self):
        self.gets[self.path] += 1
        if self.mode == "slow":
            time.sleep(0.65)
        if self.mode == "offline" or (self.mode == "failed" and self.path.endswith(".webp")):
            self.send_error(404)
            return
        super().do_GET()


def count(im, color):
    rgb = ImageColor.getrgb(color)
    return sum(
        n
        for n, p in im.convert("RGB").getcolors(im.width * im.height)
        if max(abs(x - y) for x, y in zip(rgb, p, strict=True)) < 12
    )


def verify(browser, out, name, args="", mode="", mobile=False):
    Observe.mode = mode
    Observe.gets.clear()
    page = browser.new_page(viewport={"width": 390 if mobile else 1200, "height": 860})
    page.set_default_timeout(9000)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.goto(ORIGIN + "/tests/artwork.html?" + args)
    share = page.get_by_role("button", name="Share", exact=True)
    share.wait_for()
    if mode != "slow":
        page.wait_for_load_state("networkidle")
        page.screenshot(path=out / f"{name}-screen.png", full_page=True)
    assert page.locator(".hero").get_by_text("26.5", exact=False).count()
    if mode == "display-only":
        assert page.locator(".hero .portrait").evaluate("""img=>{
          const c=document.createElement("canvas"); c.width=img.naturalWidth;c.height=img.naturalHeight;
          const ctx=c.getContext("2d");ctx.drawImage(img,0,0);
          return c.toDataURL().startsWith("data:image/png") && ctx.getImageData(0,0,1,1).data[3]===0;
        }""")
    if mode == "slow":
        assert page.locator(".hero img[data-local-art]").count() == 0
        assert page.locator(".hero img.uniform").is_visible()
    share.click()
    for scope in ("Both", "Card", "Table"):
        if scope != "Both":
            page.get_by_role("button", name=scope, exact=True).click()
        page.locator(f'img[alt="{scope} preview 1"]').wait_for()
        target = out / f"{name}-{scope}.png"
        with page.expect_download() as download:
            page.get_by_role("link", name="Save image", exact=True).click()
        download.value.save_as(target)
        with Image.open(target) as im:
            assert im.format == "PNG"
            hits = [count(im, c) for c in COLORS + MARKS]
            print(name, scope, im.size, hits, flush=True)
            if name == "single" and scope != "Table":
                assert hits[3] > 100 and count(im, "#2a6243") > 1000  # crest and faded watermark
            if mode == "display-only":
                assert hits[0] == 0 and (scope == "Table" or hits[3] > 100)
            elif mode in ("cors", "failed", "missing", "offline"):
                assert max(hits) < 10
            elif "team" in args:
                assert hits[3] > 20
                if "n=2" in args:
                    assert hits[4] > 20
            else:
                n = 3 if "n=3" in args else 2 if "n=2" in args else 1
                if "rank" in args and scope == "Card":
                    n = 1
                assert all(x > 25 for x in hits[:n])
    assert max(Observe.gets.values()) == 1, Observe.gets
    assert not errors, errors
    page.close()


def verify_refresh(browser, store, rows, root, out):
    Observe.mode = ""
    Observe.gets.clear()
    page = browser.new_page()
    page.clock.install()
    page.goto(ORIGIN + "/tests/artwork.html")
    portrait = page.locator(".hero .portrait")
    portrait.wait_for(timeout=8000)
    page.get_by_role("button", name="Share", exact=True).click()
    page.get_by_role("button", name="Card", exact=True).click()
    save = page.get_by_role("link", name="Save image", exact=True)
    previous = save.get_attribute("href", timeout=8000)
    rows[1].export = False
    sync(store, rows, root, apply=True)
    page.clock.fast_forward(16 * 60 * 1000)
    page.wait_for_function(
        """old => [...document.links].some(a =>
          a.textContent.includes('Save image') && a.href && a.href !== old)""",
        arg=previous,
        timeout=8000,
    )
    assert portrait.is_visible()
    assert portrait.get_attribute("data-initials") == "KR"
    with page.expect_download() as download:
        save.click()
    path = out / "withdrawn-export.png"
    download.value.save_as(path)
    with Image.open(path) as image:
        assert count(image, COLORS[0]) == 0
        assert count(image, "#188646") > 1000  # the fallback uniform
    rows[1].display = False
    sync(store, rows, root, apply=True)
    page.clock.fast_forward(16 * 60 * 1000)
    portrait.wait_for(state="detached", timeout=8000)
    assert Observe.gets["/api/artwork"] == 3
    assert page.locator(".hero .uniform").is_visible()
    assert page.locator(".hero .teamWatermark").is_visible()
    assert "26.5" in page.locator(".hero").inner_text()
    print("Withdrawn without reloading. Mark and result preserved.")
    page.close()


def run(out):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = Local(root / "bucket")
        rows = [entry(root, i, mark) for i in range(3) for mark in (True, False)]
        print(sync(store, rows, root, apply=True))
        with server(store.root, ORIGIN) as httpd:
            httpd.RequestHandlerClass = Observe
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            env = dict(os.environ, VITE_ARTWORK=f"http://127.0.0.1:{httpd.server_port}")
            proc = subprocess.Popen(
                ["node_modules/.bin/vite", "--host", "127.0.0.1", "--port", "5191", "--strictPort"],
                cwd="frontend",
                env=env,
            )
            try:
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError("Vite failed")
                    try:
                        with urlopen(ORIGIN, timeout=1):
                            break
                    except OSError:
                        time.sleep(0.1)
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
                    verify(browser, out, "single")
                    verify(browser, out, "duel", "n=2&style=Comparison&theme=Light", mobile=True)
                    verify(browser, out, "stack", "n=3&style=Context")
                    verify(browser, out, "leaders", "n=3&rank&theme=Light", mobile=True)
                    verify(browser, out, "team", "team&theme=Light")
                    verify(browser, out, "delayed", "style=Minimal", "slow")
                    verify(browser, out, "missing", "season=2015-16", "missing")
                    verify(browser, out, "failed", mode="failed")
                    verify(browser, out, "denied", mode="cors")
                    verify(browser, out, "offline", mode="offline")
                    rows[1].export = False
                    sync(store, rows, root, apply=True)
                    verify(browser, out, "display-only", mode="display-only")
                    verify(browser, out, "teams", "team&n=2&style=Comparison")
                    verify_refresh(browser, store, rows, root, out)
                    browser.close()
            finally:
                proc.terminate()
                proc.wait(timeout=10)
                httpd.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    out.mkdir(exist_ok=True, parents=True)
    run(out)
