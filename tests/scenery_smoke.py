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
    const { createView: create, openView: open } = RideView.prototype;
    window.motion = { frames: 0, positions: [], paints: 0, ghosts: 0, reduced: null, opening: 0, together: 0 };
    RideView.prototype.openView = async function(turn) {
        motion.together = Math.max(motion.together, ++motion.opening);
        await open.call(this, turn);
        motion.opening--;
    };
    RideView.prototype.createView = async function() {
        await create.call(this);
        if (!this.scene) return; // The graphics went away while it was loading.
        const render = this.scene.render;
        const moving = () => this.run.active && this.run.elapsed >= 1;
        this.scene.render = frame => {
            const whole = render(frame);
            motion.paints++;
            if (frame.ghost) motion.ghosts++;
            motion.reduced = frame.reducedMotion;
            if (moving()) motion.positions.push(frame.distance);
            return whole;
        };
        const count = () => {
            if (moving()) motion.frames++;
            if (!this.stopped) requestAnimationFrame(count);
        };
        requestAnimationFrame(count);
    };
}
"""

# The rider's shadow on a road that is half in the sun and half in the shade of a tree, seen from above. Gives the
# colours that show up on either side.
SHADOW = """
async () => {
    const T = await import('./vendor/three.module.js');
    const { createRiders } = await import('./rider.mjs');
    const renderer = new T.WebGLRenderer({ canvas: document.createElement('canvas') }), scene = new T.Scene();
    renderer.setSize(200, 200, false);
    const tint = [0.5, 0.6, 0.7], shade = 'float groundShade(vec3 p) { return step(p.x, -0.2); }';
    scene.add(new T.Mesh(new T.PlaneGeometry(9, 9).rotateX(-Math.PI / 2), new T.ShaderMaterial({
        vertexShader: 'varying vec3 at; void main() { at = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(at, 1.); }',
        fragmentShader: shade + `varying vec3 at;
            void main() { gl_FragColor = vec4(.8 * mix(vec3(1.), vec3(${tint}), groundShade(at)), 1.); }`,
    })));
    const riders = createRiders(scene, { shadow: tint, ground: { uniforms: {}, tint, glsl: shade } });
    const rider = riders.spawn();
    rider.update({ position: new T.Vector3(), forward: new T.Vector3(0, 0, -1), turn: 0, speed: 8, cadence: 80, dt: 0.05,
        sun: new T.Vector3(0.5, 0.8, 0).normalize() });
    rider.root.visible = false;
    const above = new T.OrthographicCamera(-1.5, 1.5, 1.5, -1.5, 1, 20);
    above.position.y = 10;
    above.lookAt(0, 0, 0);
    renderer.render(scene, above);
    const gl = renderer.getContext(), pixels = new Uint8Array(200 * 200 * 4), sides = { sun: {}, tree: {} };
    gl.readPixels(0, 0, 200, 200, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    for (let i = 0; i < 40000; i++) {
        const x = i % 200, side = x < 84 ? sides.tree : x > 88 ? sides.sun : null, rgb = pixels.slice(4 * i, 4 * i + 3).join();
        if (side) side[rgb] = (side[rgb] || 0) + 1;
    }
    riders.dispose();
    renderer.dispose();
    return sides;
}
"""

# One frame of the stylised scenery. cut: how much the sky changes from one column of pixels to the next, straight
# behind the rider. The two ends of the painted sky meet there, in the middle of the front view. sample: a few hundred
# colours from all over the picture. bare: leave out what the course file says about the land beside the road.
LANDSCAPE = """
async ({ course, quality, view, distance = 2500, altitude = 2200, grade = 2, bare = false }) => {
    const { createScenery } = await import('./scenery.mjs');
    const { getCourses } = await import('./routes.mjs');
    const T = await import('./vendor/three.module.js');
    const canvas = document.createElement('canvas'), w = 640, h = 400;
    canvas.style.cssText = `position:fixed;inset:0;width:${w}px;height:${h}px;z-index:9`;
    document.body.append(canvas);
    const lookAt = T.Camera.prototype.lookAt;
    let camera;
    T.Camera.prototype.lookAt = function (...at) {
        if (this.isPerspectiveCamera) camera = this;
        return lookAt.apply(this, at);
    };
    const profile = (await getCourses()).find((c) => c.id === course);
    if (bare) delete profile.land;
    const scene = createScenery(canvas, { theme: profile.scenery || course, quality, profile });
    const gl = canvas.getContext('webgl2'), pixels = new Uint8Array(w * h * 4), corner = 4 * (w * h - 1) + 3;
    // False until everything that belongs in the picture has arrived.
    const draw = () => scene.render({ distance, speed: 8, grade, altitude, progress: 0.3, cadence: 85, view, reducedMotion: true });
    for (let i = 0; i < 400 && draw() === false; i++) await new Promise((r) => setTimeout(r, 25));
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    T.Camera.prototype.lookAt = lookAt;
    const behind = new T.Vector3(0, 0.35, 1).add(camera.position).project(camera);
    let cut = 0;
    for (const x of [-1, 0, 1].map((n) => n + Math.round(((behind.x + 1) * w) / 2))) {
        let step = 0;
        for (let i = 4 * ((h - 40) * w + x); i < pixels.length; i += 4 * w)
            for (const c of [0, 1, 2]) step += pixels[i + c] - pixels[i + c - 4];
        cut = Math.max(cut, Math.abs(step) / 40);
    }
    scene.dispose();
    canvas.remove();
    return { drawn: pixels[corner] === 255, cut, sample: [...pixels].filter((_, i) => i % 1003 === 0) };
}
"""


# One frame of a landscape from survey data, half a kilometre into the course, in the middle of it and near its end.
# colours: how many different ones a picture has, so that a blank or a black one does not pass.
SURVEYED = """
async ({ course, quality, views }) => {
    const { openLandscape } = await import('./landscapes.mjs');
    const { getCourses } = await import('./routes.mjs');
    const canvas = document.createElement('canvas'), w = 640, h = 400;
    canvas.style.cssText = `position:fixed;inset:0;width:${w}px;height:${h}px;z-index:9`;
    document.body.append(canvas);
    const profile = (await getCourses()).find((c) => c.id === course);
    const scene = await openLandscape(canvas, { profile, quality });
    const gl = canvas.getContext('webgl2'), seen = [];
    for (const [k, view] of views.entries()) {
        const distance = [500, profile.length / 2, profile.length - 300][k];
        await scene.settle(distance);
        const draw = () => scene.render({ distance, speed: 0, cadence: 85, view, reducedMotion: true, still: true });
        for (let i = 0; i < 400 && draw() === false; i++) await new Promise((r) => setTimeout(r, 25));
        draw();
        const width = gl.drawingBufferWidth, height = gl.drawingBufferHeight, pixels = new Uint8Array(width * height * 4);
        gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
        const colours = new Set();
        for (let i = 0; i < pixels.length; i += 4 * 37) colours.add((pixels[i] >> 3) * 1024 + (pixels[i + 1] >> 3) * 32 + (pixels[i + 2] >> 3));
        seen.push({ distance: Math.round(distance), view, colours: colours.size, error: gl.getError() });
    }
    const left = () => scene.info.memory.geometries + scene.info.memory.textures;
    const used = left();
    scene.dispose();
    canvas.remove();
    return { seen, used, left: left() };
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
    for n, route in enumerate(("zurich", "aurora", "buchenegg", "alpine", "lanzarote")):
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
            # On a Mac with the graphics chip, as in a ride. Without one a landscape takes minutes to draw.
            args=["--enable-web-bluetooth", *(["--use-angle=metal"] if sys.platform == "darwin" else [])],
        )

        def screen(name):
            if save:
                page.screenshot(path=str(save / (name + ".png")), full_page=name.startswith("home"))

        for w, h, route in [
            (1440, 900, "zurich"),
            (390, 844, "aurora"),
            (844, 390, "buchenegg"),
            (1024, 768, "alpine"),
            (820, 1180, "lanzarote"),
        ]:
            page = browser.new_page(
                viewport={"width": w, "height": h},
                service_workers="block",
                has_touch=w < 1100,
                reduced_motion="reduce" if w == 390 else "no-preference",
            )
            page.set_default_timeout(30000)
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

        # Every landscape from survey data that is built, in both qualities.
        page = browser.new_page(viewport={"width": 640, "height": 400}, service_workers="block")
        page.set_default_timeout(120000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        # Three.js only warns about a shader that does not compile. The browser's own notes are about this test.
        notes = ("Service Worker registration blocked", "GPU stall due to ReadPixels")
        page.on("console", lambda e: errors.append(e.text) if e.type in ("error", "warning") and not any(n in e.text for n in notes) else None)
        page.goto(url, wait_until="networkidle")
        surveyed = sorted(p.parent.name for p in (ROOT / "studio").glob("survey/*/course.json"))
        for course in surveyed:
            for quality in ("high", "low"):
                spot = {"course": course, "quality": quality, "views": ["follow", "drone", "front"]}
                got = page.evaluate(SURVEYED, spot)
                assert not errors, (course, quality, errors)
                assert all(s["colours"] > 200 and not s["error"] for s in got["seen"]), (course, quality, got)
                assert got["left"] <= 2 < got["used"], f"{course} leaves {got['left']} of {got['used']} textures and shapes behind"
            print("PASS surveyed", course, got, flush=True)
        page.close()

        # A course keeps the drawn scenery when its landscape is not there, is damaged, or comes without the ground.
        broken = {"missing": ("**", 404), "damaged": ("road.bin*", 200), "without ground": ("1-*.bin*", 404)}
        for what, (files, status) in broken.items():
            page = browser.new_page(viewport={"width": 640, "height": 400}, service_workers="block")
            page.set_default_timeout(120000)
            told = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda e: told.append(e.text))
            page.route("**/survey/tremola/" + files, lambda r: r.fulfill(status=status, body=b"no landscape"))
            page.add_init_script("localStorage.setItem('sihl-settings',JSON.stringify({mirror:false,sounds:false}))")
            page.goto(url, wait_until="networkidle")
            page.locator('[data-id="tremola"]').first.click()
            page.evaluate(TRACK_MOTION)
            page.locator("[data-action=demo]").click()
            page.wait_for_function("() => motion.paints > 3")
            assert any("Surveyed scenery unavailable" in t for t in told) and not errors, (what, told, errors)
            assert not page.evaluate("document.querySelector('#ride').classList.contains('flat-view')"), what
            print("PASS landscape", what, flush=True)
            page.close()

        # A tablet takes the graphics away from an app in the background. The landscape comes back, also when it was
        # still loading. Two that load at once would spoil each other's picture.
        for ready in ("motion.paints > 3", "window.graphics") if surveyed else ():
            page = browser.new_page(viewport={"width": 1024, "height": 768}, service_workers="block")
            page.set_default_timeout(120000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(
                """localStorage.setItem('sihl-settings', JSON.stringify({ mirror: false, sounds: false }));
                const get = HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext = function (...a) {
                    const gl = get.apply(this, a);
                    if (this.id === 'landscape') window.graphics ||= gl.getExtension('WEBGL_lose_context');
                    return gl;
                };"""
            )
            page.goto(url, wait_until="networkidle")
            page.locator(f'[data-id="{surveyed[0]}"]').first.click()
            page.evaluate(TRACK_MOTION)
            page.locator("[data-action=demo]").click()
            page.wait_for_function(f"() => {ready}")
            page.evaluate("graphics.loseContext()")
            page.wait_for_function("() => document.querySelector('#ride').classList.contains('flat-view')")
            before = page.evaluate("motion.paints")
            page.evaluate("graphics.restoreContext()")
            page.wait_for_function("n => motion.paints > n + 3", arg=before)
            page.wait_for_function("() => landscape.style.visibility === ''")
            assert not page.evaluate("document.querySelector('#ride').classList.contains('flat-view')") and not errors, errors
            assert page.evaluate("motion.together") == 1, "Two landscapes were loading at once"
            print("PASS lost graphics", surveyed[0], ready, flush=True)
            page.close()

        page = browser.new_page(viewport={"width": 640, "height": 400}, service_workers="block")
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
        page.goto(url, wait_until="networkidle")
        # 80% grey, and the same in the shade.
        lit, dark = [204, 204, 204], [102, 122, 143]
        sides = page.evaluate(SHADOW)
        for side, colours in sides.items():
            shown = [list(map(int, c.split(","))) for c in colours]
            allowed = [lit, dark] if side == "sun" else [dark]
            assert all(any(max(abs(a - b) for a, b in zip(c, want)) <= 2 for want in allowed) for c in shown), (side, colours)
            assert len(shown) >= len(allowed), "The rider has no shadow in the sun"
        print("PASS shadows", flush=True)
        # Places where no tree or house covers the sky behind the rider.
        for theme, distance in (("zurich", 2500), ("buchenegg", 2500), ("alpine", 2500), ("aurora", 2500), ("lanzarote", 9000)):
            for quality in ("high", "low"):
                for view in ("follow", "front"):
                    spot = {"course": theme, "distance": distance, "quality": quality, "view": view}
                    seen = page.evaluate(LANDSCAPE, spot)
                    assert seen["drawn"] and not errors, (theme, quality, view, errors)
                    assert view != "front" or seen["cut"] < 15, f"The sky is cut in two behind the rider, {theme}: {seen}"
            print("PASS stylised", theme, flush=True)
        # The land beside the road shows in the picture: vines, houses, woods, cobbles, lava and the sea.
        for course, distance in (
            ("leman", 16000), ("bielersee", 8000), ("chasseral", 500), ("scheidegg", 4200), ("tremola", 9000),
            ("lanzarote", 36800), ("lanzarote", 161000),
        ):
            spot = {"course": course, "distance": distance, "altitude": 1000, "quality": "high", "view": "first"}
            shown, bare = page.evaluate(LANDSCAPE, spot), page.evaluate(LANDSCAPE, {**spot, "bare": True})
            assert shown["drawn"] and bare["drawn"] and not errors, (course, errors)
            changed = sum(abs(a - b) > 9 for a, b in zip(shown["sample"], bare["sample"])) / len(bare["sample"])
            assert changed > 0.05, f"Nothing along {course} but {changed:.0%} of the picture"
            print("PASS land beside the road", course, distance, f"{changed:.0%}", flush=True)
        # On a climb the horizon drops, but not by the sea: boats and shore would hang in the air.
        moved = {}
        for distance in (36800, 48000):
            spot = {"course": "lanzarote", "distance": distance, "quality": "high", "view": "first"}
            flat, climb = (page.evaluate(LANDSCAPE, {**spot, "grade": grade})["sample"] for grade in (0, 6))
            moved[distance] = sum(abs(a - b) > 9 for a, b in zip(flat, climb)) / len(flat)
        assert moved[36800] < 0.2 < moved[48000], f"The sea leaves the shore on a climb: {moved}"
        print("PASS sea on a climb", moved, flush=True)
        page.close()
        browser.close()
    app.shutdown()
    app.server_close()
    assert not errors, errors
    assert len(store.agenda()["history"]) == 5, "A preview was saved"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.save:
        args.save.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.save)
