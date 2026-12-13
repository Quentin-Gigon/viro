"""Render actual Sihl scenes and menus in Chromium without access to the rider's data or devices."""

import argparse
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))


def run(folder, save):
    os.environ["SIHL_HOME"] = str(folder)
    import server
    import store

    assert store.ROOT == folder
    app = server.make_server(0, linked=True)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    store.publish(
        dict(
            date=str(store.today()),
            title="Lakeside spin",
            status="ready",
            limited=False,
            note="A relaxed ride along the lakeshore. Stay comfortable and let your legs spin easily.",
            steps=[
                dict(label="Warm-up", seconds=300, **{"from": 90}, to=125),
                dict(label="Cruise", seconds=1200, **{"from": 135}),
                dict(label="Cool-down", seconds=300, **{"from": 125}, to=90),
            ],
            mode="guided",
            route="zurich",
            cap=185,
            cadence=[83, 95],
        )
    )
    url = f"http://127.0.0.1:{app.server_port}/"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            executable_path=os.getenv("CHROMIUM_BIN") or None,
            args=["--enable-web-bluetooth"],
        )

        def screen(name):
            if save:
                page.screenshot(path=str(save / (name + ".png")), full_page=name.startswith("home"))

        for w, h, route in [
            (1440, 900, "zurich"),
            (390, 844, "aurora"),
            (844, 390, "buchenegg"),
            (1024, 768, "alpine"),
        ]:
            page = browser.new_page(viewport=dict(width=w, height=h), service_workers="block")
            page.set_default_timeout(9500)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda e: (
                    errors.append(e.text) if e.type == "error" or "Map view active" in e.text else None
                ),
            )
            page.on(
                "request",
                lambda req: (
                    errors.append("External request")
                    if not req.url.startswith((url, "blob:", "data:"))
                    else None
                ),
            )
            page.add_init_script(
                "localStorage.setItem('sihl-settings',JSON.stringify({mirror:false,sounds:false}))"
            )
            page.goto(url, wait_until="networkidle")
            expect(page.locator("h1")).to_have_text("Lakeside spin")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            screen(f"home-{w}")
            if route != "zurich":
                page.locator('[data-id="' + route + '"]').first.click()
            page.locator("[data-action=demo]").click()
            expect(page.locator("#ride")).to_be_visible()
            page.wait_for_function("""()=>document.querySelector('#rideTime').textContent>='00:04'""")
            assert page.evaluate(
                "!!document.querySelector('#landscape')?.getContext('webgl2') && !document.querySelector('#ride').classList.contains('flat-view')"
            )
            assert page.evaluate("""()=>[...document.querySelectorAll('#ride .ride-actions button')].every(b=>{
                const r=b.getBoundingClientRect();
                return r.left>=0 && r.right<=innerWidth && r.bottom<=innerHeight && r.top>=0;
            })"""), (w, h)
            screen("scene-" + route)
            page.keyboard.press("h")
            expect(page.locator("#unfocus")).to_be_visible()
            screen("landscape-" + route)
            page.keyboard.press("h")
            page.keyboard.press("Space")
            expect(page.locator("#hold")).to_be_visible()
            page.locator("[data-action=resume]").click()
            page.locator("[data-action=finish]:visible").click()
            page.locator("[data-action=saveFinish]").click()
            expect(page.locator("dialog")).to_contain_text("Preview only")
            assert page.evaluate(
                'document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth+1'
            )
            screen("review-" + route)
            print("PASS", route, w, h, flush=True)
            page.close()
        browser.close()
    app.shutdown()
    app.server_close()
    assert not errors, errors
    assert not store.agenda()["history"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.save:
        args.save.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.save)
