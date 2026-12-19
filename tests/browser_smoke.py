"""End-to-end test with a simulated KICKR, real Chromium and isolated Viro storage.

Run with Python 3.10+ and Playwright. Does not use the personal server or health store.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))


def wait_packet(p, expression):
    deadline = time.monotonic() + 7
    while time.monotonic() < deadline:
        if p.evaluate(expression):
            return
        p.wait_for_timeout(70)
    raise AssertionError(
        (expression, p.evaluate("testBike.writes"), p.locator("body").inner_text()[-800:])
    )


def action(p, act):
    return p.locator(f'button[data-action="{act}"]:visible')


def press(p, act):
    action(p, act).last.click()


def pedal(p, watts=110, rpm=90):
    p.evaluate("([power,cadence])=>Object.assign(testBike,{power,cadence})", [watts, rpm])


def test_all(playwright, folder):
    os.environ["SIHL_HOME"] = str(folder)
    import server
    import store

    assert store.ROOT == folder, "Never run against real storage"
    app = server.make_server(
        0, domain="test.example:9443", owner="local", linked=True, defaults={"ftp": 213, "kg": 71}
    )
    # A placeholder Strava app shows the button. Nothing here presses it or reaches Strava.
    app.strava.keys = {"client_id": "1", "client_secret": "x" * 40}
    thread = threading.Thread(target=app.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{app.server_port}/"

    def coach(*a, expect_failure=False):
        result = subprocess.run(
            [sys.executable, str(ROOT / "bridge" / "coach.py"), *a], capture_output=True, text=True
        )
        if expect_failure:
            assert result.returncode
            return
        assert not result.returncode, result.stderr
        return json.loads(result.stdout)

    coach(
        "ride",
        "today",
        "Synthetic test",
        "5@90-110/Start",
        "15@110/Steady",
        "5@110-90/Finish",
        "--mode",
        "guided",
        "--limited",
        "--cap",
        "120",
        "--cadence",
        "78-95",
        "--hr-limit",
        "135",
        "--pending",
    )
    browser = playwright.chromium.launch(
        headless=True, executable_path=os.getenv("CHROMIUM_BIN") or None
    )
    context = browser.new_context(viewport={"width": 1250, "height": 780}, accept_downloads=True)
    errors = []

    def new_page(ble=True):
        p = context.new_page()
        p.set_default_timeout(9200)
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        if ble:
            p.add_init_script(path=str(ROOT / "tests/fake-bluetooth.js"))
        p.add_init_script(
            "localStorage.setItem('sihl-settings',JSON.stringify({quality:'map',sounds:false,ftp:213,kg:71}))"
        )
        return p

    remote = new_page(False)
    remote.set_viewport_size({"width": 390, "height": 844})
    remote.goto(url + "remote")
    p = new_page()
    p.goto(url)
    expect(p.locator(".origin").first).to_contain_text("Waiting for")
    assert action(p, "beginPair").count() == 0
    press(p, "about")
    expect(p.locator("#sheet")).to_contain_text("Viro")
    press(p, "close")
    press(p, "remote")
    expect(p.locator(".remote-code")).to_contain_text("https://test.example:9443/remote")
    p.wait_for_function("document.querySelector('.remote-code img')?.naturalWidth>0")
    press(p, "close")
    coach("approve", "today")
    press(p, "refresh")
    expect(action(p, "beginPair")).to_be_visible()
    press(p, "mode")
    expect(p.locator("[data-id=erg]")).to_be_disabled()
    expect(p.locator("[data-id=terrain]")).to_be_disabled()
    press(p, "close")
    print("PASS Dated pending and morning approval, restrictions", flush=True)
    press(p, "devices")
    press(p, "strap")
    expect(p.locator("#strapInfo")).to_contain_text("117 bpm")
    press(p, "close")
    press(p, "beginPair")
    expect(p.locator("#cue")).to_contain_text("waiting for power")
    assert p.evaluate("testBike.writes") == []
    pedal(p)
    expect(p.locator("#heart")).to_have_text("117")
    expect(p.locator("#cadence")).to_have_text("90")
    expect(p.locator("#power")).to_have_text("110")
    wait_packet(p, "testBike.writes.length>=3")
    writes = p.evaluate("testBike.writes")
    assert [c[0] for c in writes][:3] == [0, 7, 17], writes
    expect(remote.locator("#remoteWatts")).to_have_text("110")
    remote.locator("#remDown").click()
    expect(p.locator("#gear")).to_have_text("5")
    wait_packet(p, "testBike.writes.some(b=>b[0]===17 && b[4]===255)")
    remote.locator("#remPause").click()
    expect(p.locator("#hold")).to_be_visible()
    wait_packet(p, "testBike.writes.some(b=>b[0]===8 && b[1]===2)")
    assert not any(b[0] == 5 for b in p.evaluate("testBike.writes"))
    print("PASS FTMS ride, HR strap, remote shift, remote pause, neutral release", flush=True)
    press(p, "resume")
    p.evaluate("testBike.hr=141")
    expect(p.locator("#alert")).to_contain_text("heart rate")
    p.evaluate("testBike.hr=118")
    p.evaluate("testBike.disconnect()")
    expect(action(p, "repair")).to_be_visible()
    press(p, "repair")
    expect(action(p, "resume")).to_be_visible()
    press(p, "resume")
    pedal(p, 105)
    expect(p.locator("#power")).to_have_text("105")
    p.wait_for_timeout(1500)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("dialog")).to_contain_text("Saved to your coach")
    expect(p.locator("#dialogTitle")).to_have_text("Ride ended early")
    expect(p.locator("#sampleReadout")).to_contain_text("rpm")
    p.locator("#scrub").press("Home")
    expect(p.locator("#sampleReadout")).to_contain_text("00:01")
    assert len(store.agenda()["history"]) == 1
    summary = store.agenda()["history"][0]
    assert summary["avgHr"] and summary["np"] is None and summary["avgPower"] > 0
    expect(action(p, "strava")).to_have_text("Send to Strava")
    expect(p.locator("#stravaStatus")).to_be_hidden()
    for a in ["fit", "tcx"]:
        with p.expect_download() as download:
            press(p, a)
        out = folder / ("Ride." + a)
        download.value.save_as(out)
        assert out.stat().st_size > 100
        if a == "fit":
            assert out.read_bytes()[8:12] == b".FIT"
        else:
            assert "TrainingCenterDatabase" in out.read_text()
            # Course positions are opt-in under Ride settings and off by default.
            assert "<Position>" not in out.read_text()
    p.fill("[name=rpe]", "3")
    p.fill("[name=pain]", "0")
    p.fill("[name=note]", "Felt good <test>")
    p.locator("#feedbackForm [type=submit]").click()
    expect(p.locator(".ride-row")).to_have_count(1)
    press(p, "showRide")
    expect(p.locator("[name=note]")).to_have_value("Felt good <test>")
    press(p, "close")
    # Opting in adds the public Zürich course positions, starting near Bürkliplatz.
    press(p, "settings")
    p.check("#settingsForm [name=positions]")
    p.locator("#settingsForm [type=submit]").click()
    press(p, "showRide")
    with p.expect_download() as download:
        press(p, "tcx")
    download.value.save_as(folder / "Mapped.tcx")
    assert "<Position><LatitudeDegrees>47.36" in (folder / "Mapped.tcx").read_text()
    press(p, "close")
    press(p, "home")
    expect(action(p, "doneToday")).to_be_visible()
    expect(p.locator("h1")).to_have_text("Partial ride saved")
    print("PASS disconnect, reconnect, save, FIT/TCX downloads, ride feedback & history", flush=True)
    press(p, "demo")
    p.wait_for_timeout(1350)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Preview only")
    press(p, "close")
    assert len(store.agenda()["history"]) == 1
    coach("rest", "today", "Easy day", "--note", "Take the day off.")
    p.reload()
    expect(p.locator("h1")).to_have_text("Easy day")
    assert action(p, "start").count() == 0
    coach("ride", "today", "Updated", "12@110/Test", "--mode", "erg", "--slot", "2")
    p.reload()
    expect(p.locator("h1")).to_have_text("Updated")
    press(p, "beginPair")
    expect(action(p, "start")).to_be_visible()
    press(p, "start")
    pedal(p)
    wait_packet(p, "testBike.writes.some(b=>b[0]===5)")
    p.evaluate("testBike.drop=true")
    expect(p.locator("#hold")).to_contain_text("Power signal lost")
    p.evaluate("testBike.drop=false")
    press(p, "resume")
    expect(p.locator("#cue")).to_be_visible()
    p.wait_for_timeout(1250)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Saved to your coach")
    assert len(store.agenda()["history"]) == 2
    press(p, "close")
    press(p, "workouts")
    press(p, "build")
    p.locator("#builder [name=title]").fill("Ride test")
    press(p, "addStep")
    press(p, "repeatSteps")
    expect(p.locator(".editor-row")).to_have_count(4)
    p.locator("#builder [type=submit]").click()
    press(p, "workouts")
    expect(p.locator(".workout-card").filter(has_text="Ride test")).to_have_count(1)
    print("PASS demo isolation, rest, ERG start, timeout pause and workout builder", flush=True)
    # Imports must not execute their XML labels as HTML or transmit a route to another service.
    zwo = b'<workout_file><name>A &amp; B</name><workout><Warmup Duration="90" PowerLow=".4" PowerHigh=".5"/><IntervalsT Repeat="3" OnDuration="20" OffDuration="30" OnPower=".6" OffPower=".4"/></workout></workout_file>'
    p.locator("#zwoFile").set_input_files(dict(name="test.zwo", mimeType="application/xml", buffer=zwo))
    press(p, "workouts")
    entry = p.locator(".workout-card").filter(has_text="A & B")
    expect(entry).to_have_count(1)
    entry.locator('[data-action="viewSteps"]').click()
    expect(p.locator("ol.steps li")).to_have_count(7)
    with p.expect_download() as zdownload:
        press(p, "zwoExport")
    assert b"A &amp; B" in zdownload.value.path().read_bytes()
    press(p, "close")
    press(p, "home")
    gpx = b'<gpx><trk><name>Lake &lt;img&gt;</name><trkseg><trkpt lat="47.1" lon="8.1"><ele>500</ele></trkpt><trkpt lat="47.11" lon="8.11"><ele>510</ele></trkpt></trkseg></trk></gpx>'
    p.locator("#gpxFile").set_input_files(
        dict(name="Lake.gpx", mimeType="application/gpx+xml", buffer=gpx)
    )
    expect(p.locator("#dialogTitle")).to_have_text("Lake <img>")
    assert p.locator("#dialogTitle img").count() == 0
    press(p, "close")
    print("PASS QR, review timeline, GPX import, ZWO round-trip and XML escaping", flush=True)
    coach("ride", "today", "Connection test", "120@95/Spin", "--slot", "3")
    p.reload()
    press(p, "beginPair")
    pedal(p, 99)
    expect(p.locator("#power")).to_have_text("99")
    p.wait_for_timeout(1600)
    press(p, "finish")
    press(p, "discardTest")
    press(p, "discardTest")
    expect(p.locator("#site")).to_be_visible()
    assert len(store.agenda()["history"]) == 2
    expect(action(p, "start")).to_be_visible()
    press(p, "start")
    pedal(p, 115)
    expect(p.locator("#power")).to_have_text("115")
    p.wait_for_timeout(2100)
    p.wait_for_function("navigator.serviceWorker.controller !== null")
    urls = p.evaluate(
        "async()=> (await Promise.all((await caches.keys()).map(async k=>(await (await caches.open(k)).keys()).map(r=>r.url)))).flat()"
    )
    assert any(x.endswith("/scenery.mjs") for x in urls) and not any("/api/" in x for x in urls)
    context.set_offline(True)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Saved on this device")
    press(p, "close")
    p.reload()
    expect(p.locator(".pill.warning")).to_contain_text("Offline")
    assert action(p, "beginPair").count() == 0 and action(p, "start").count() == 0
    assert len(store.agenda()["history"]) == 2
    press(p, "demo")
    p.wait_for_timeout(1450)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Preview only")
    press(p, "close")
    context.set_offline(False)
    press(p, "history")
    expect(p.locator(".ride-row")).to_have_count(3)
    p.wait_for_function("async()=> (await (await fetch('/api/agenda')).json()).history.length===3")
    press(p, "refresh")
    assert len(store.agenda()["history"]) == 3
    assert app.live.read() is None
    print(
        "PASS short test discard, offline preview, safe cache, queued save and idempotent recovery",
        flush=True,
    )
    coach("ride", "today", "Recover me", "70@102/Steady", "--slot", "4")
    p.reload()
    expect(p.locator("h1")).to_have_text("Recover me")
    press(p, "settings")
    p.locator("[name=mirror]").uncheck()
    p.locator("#settingsForm [type=submit]").click()
    press(p, "beginPair")
    pedal(p, 103)
    p.wait_for_timeout(550)
    if not p.locator("#power").count():
        print(
            "Start failed",
            p.locator("#toast").inner_text(),
            p.locator("body").inner_text()[:200],
            flush=True,
        )
    expect(p.locator("#power")).to_have_text("103")
    p.wait_for_timeout(2400)
    press(p, "pause")
    p.wait_for_function(
        "async()=> (await (await import('/data.mjs')).localRides()).some(r=>r.state==='interrupted')"
    )
    checkpoint = p.evaluate("async()=> (await (await import('/data.mjs')).localRides())[0]")
    assert checkpoint["samples"]
    p.close()
    p = new_page()
    p.goto(url)
    press(p, "history")
    p.locator("button.ride-row").filter(has_text="Recover me").click()
    expect(action(p, "recover")).to_be_visible()
    press(p, "recover")
    expect(p.locator("#cue")).to_contain_text("waiting for power")
    assert not p.evaluate("testBike.writes")
    pedal(p, 98)
    expect(p.locator("#power")).to_have_text("98")
    p.wait_for_timeout(1800)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Saved to your coach")
    recovered = store.get_ride(checkpoint["id"])
    assert recovered["elapsed"] > checkpoint["elapsed"]
    assert recovered["samples"][0]["watts"] == 103 and recovered["samples"][-1]["watts"] == 98
    assert [z["t"] for z in recovered["samples"]] == list(range(1, len(recovered["samples"]) + 1))
    assert len(store.agenda()["history"]) == 4
    assert not p.evaluate("async()=> (await (await import('/data.mjs')).localRides()).length")
    print(
        "PASS tab interruption, pairing again, no premature command and one continuous saved ride",
        flush=True,
    )
    assert not errors, errors
    browser.close()
    app.shutdown()
    app.server_close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        test_all(playwright, Path(tmp))
