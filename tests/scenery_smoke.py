"""Render actual Viro scenes and menus in Chromium without access to the rider's data or devices."""

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))

# Inspect the frames actually passed to the renderer. A fast standalone WebGL
# benchmark can miss a stationary camera fed by a slower trainer timer.
TRACK_MOTION = """
async () => {
    const { RideView } = await import('./ride.mjs');
    const create = RideView.prototype.createView;
    window.motion = { frames: 0, positions: [], paints: 0, ghosts: 0, reduced: null };
    RideView.prototype.createView = async function() {
        await create.call(this);
        const render = this.scene.render;
        const moving = () => this.run.active && this.run.elapsed >= 1;
        this.scene.render = frame => {
            render(frame);
            motion.paints++;
            if (frame.ghost) motion.ghosts++;
            motion.reduced = frame.reducedMotion;
            if (moving()) motion.positions.push(frame.distance);
        };
        const count = () => {
            if (moving()) motion.frames++;
            if (!this.stopped) requestAnimationFrame(count);
        };
        requestAnimationFrame(count);
    };
}
"""


def run(folder, save):
    os.environ["SIHL_HOME"] = str(folder)
    import server
    import store

    assert store.ROOT == folder
    app = server.make_server(0, linked=True)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    store.publish(
        {
            "date": str(store.today()),
            "title": "Lakeside spin",
            "status": "ready",
            "limited": False,
            "note": "A relaxed ride along the lakeshore. Stay comfortable and let your legs spin easily.",
            "steps": [
                {"label": "Warm-up", "seconds": 300, "from": 90, "to": 125},
                {"label": "Cruise", "seconds": 1200, "from": 135},
                {"label": "Cool-down", "seconds": 300, "from": 125, "to": 90},
            ],
            "mode": "guided",
            "route": "zurich",
            "cap": 185,
            "cadence": [83, 95],
        }
    )
    # Each course has a saved ride, so that a ghost rides along in every scene.
    start = int((time.time() - 3600) * 1000)
    for n, route in enumerate(("zurich", "aurora", "buchenegg", "alpine")):
        store.save_ride(
            {
                "id": "best-ride-" + route,
                "title": "Best ride",
                "courseName": route,
                "route": route,
                "mode": "terrain",
                "source": "trainer",
                "startedAt": start + n * 300000,
                "endedAt": start + n * 300000 + 120000,
                "elapsed": 120,
                "distance": 840,
                "ascent": 0,
                "samples": [
                    {"t": t, "at": start + n * 300000 + t * 1000, "distance": 7 * t, "speed": 7, "watts": 200, "rpm": 85}
                    for t in range(1, 121)
                ],
            }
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
            page = browser.new_page(
                viewport={"width": w, "height": h},
                service_workers="block",
                has_touch=w < 1100,
                reduced_motion="reduce" if w == 390 else "no-preference",
            )
            page.set_default_timeout(9500)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda e: (
                    errors.append(e.text)
                    if e.type == "error" or "Map view active" in e.text or "Surveyed scenery unavailable" in e.text
                    else None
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
            page.evaluate(TRACK_MOTION)
            page.locator("[data-action=demo]").click()
            expect(page.locator("#ride")).to_be_visible()
            page.wait_for_function("""()=>document.querySelector('#rideTime').textContent>='00:04'""")
            metrics = page.evaluate("motion")
            positions = metrics["positions"]
            assert metrics["reduced"] == (w == 390)
            assert len(positions) >= 0.9 * metrics["frames"] > 2
            assert positions == sorted(positions)
            assert len(set(positions)) >= 0.9 * len(positions), "Scenery stutters between trainer ticks"
            assert metrics["ghosts"], "The best ride is missing"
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
            page.wait_for_timeout(160)
            paused = page.evaluate("motion.paints")
            page.wait_for_timeout(350)
            assert page.evaluate("motion.paints") == paused, "Idle scene is still animating"
            if w == 844:
                page.set_viewport_size({"width": h, "height": w})
                page.wait_for_function("n => motion.paints > n", arg=paused)
                assert page.evaluate("landscape.width < landscape.height")
            count = page.evaluate("motion.positions.length")
            page.locator("[data-action=resume]").click()
            page.wait_for_function(
                "n => motion.positions.length > n && motion.positions.at(-1) > motion.positions[n-1]",
                arg=count,
            )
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
    assert len(store.agenda()["history"]) == 4, "A preview was saved"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.save:
        args.save.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.save)
