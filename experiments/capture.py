"""Record only the local dashboard in an isolated Chrome context, never the desktop."""

import argparse
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8501"


def local_only(route):
    if urlparse(route.request.url).hostname in ("127.0.0.1", "localhost"):
        route.continue_()
    else:
        route.abort()


def capture(output, video=False):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        size = {"width": 1440, "height": 920}
        opts = {"record_video_dir": output, "record_video_size": size} if video else {}
        context = browser.new_context(viewport=size, locale="fr-FR", **opts)
        context.route("**/*", local_only)
        page = context.new_page()
        page.goto(URL, wait_until="domcontentloaded")
        page.locator(".instrument-deck").wait_for(timeout=30000)
        page.locator(".js-plotly-plot").first.wait_for()
        if video:
            with subprocess.Popen(["docker", "compose", "exec", "-T", "gateway",
                                   "python", "-m", "lab.demo"], cwd=ROOT, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8") as demo:
                first = demo.stdout.readline()
                match = re.search(r"\blive-[a-f0-9]+\b", first)
                if not match:
                    raise RuntimeError("Pas de nouvelle séance : " + first)
                run = match.group()
                page.locator(".run-band").get_by_text(run, exact=True).wait_for(timeout=20000)
                page.locator(".instrument-deck").evaluate("el => el.scrollIntoView({block:'start'})")
                deadline = time.monotonic() + 60
                while demo.poll() is None and time.monotonic() < deadline:
                    page.wait_for_timeout(500)
                console, _ = demo.communicate(timeout=5)
                if demo.returncode:
                    raise RuntimeError(console)
                print(first.strip(), console.strip(), sep="\n")
                page.wait_for_timeout(2500)
                page.get_by_text("Pourquoi la bascule ? Voir les indices et la chronologie", exact=True).click()
                page.locator(".decision-strip:not(.visit-story)").scroll_into_view_if_needed()
                page.wait_for_timeout(3000)
                page.locator(".event-scroll").scroll_into_view_if_needed()
                page.wait_for_timeout(2000)
            recording = page.video
            context.close()
            final = output / (run + ".webm")
            recording.save_as(final)
            recording.delete()
            print(final)
        else:
            for name, dimensions in (("bureau", size), ("mobile", {"width": 390, "height": 844})):
                page.set_viewport_size(dimensions)
                page.wait_for_timeout(600)
                if page.locator('[data-testid="stException"]').count():
                    raise RuntimeError("Exception Streamlit visible.")
                overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
                if overflow:
                    raise RuntimeError("Débordement horizontal : " + name)
                page.screenshot(path=output / (name + ".png"), full_page=True)
                print(name, "OK")
            context.close()
        browser.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", action="store_true")
    p.add_argument("--output", type=Path, default=ROOT / "data" / "captures")
    args = p.parse_args()
    capture(args.output, args.video)
