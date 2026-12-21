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


def wait_packet(p, expression, timeout=7):
    deadline = time.monotonic() + timeout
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
    # Pending morning check: the coach only suggests; the rider can still connect and ride.
    expect(p.locator(".coach-advice")).to_contain_text("waiting for the morning check")
    expect(action(p, "beginPair")).to_be_visible()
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
    expect(p.locator(".coach-advice")).to_contain_text("Coach suggests an easy, shorter ride")
    press(p, "mode")
    expect(p.locator("[data-id=erg]")).to_be_enabled()
    expect(p.locator("[data-id=terrain]")).to_be_enabled()
    expect(p.locator("#sheet")).to_contain_text("Coach suggests a flat road")
    press(p, "close")
    # A library workout on a coach-limited day loads with Start, the coach ride one tap away.
    press(p, "workouts")
    action(p, "selectWorkout").nth(1).click()
    expect(p.locator(".origin").first).to_contain_text("Workout library")
    expect(action(p, "beginPair")).to_be_visible()
    expect(p.locator(".coach-advice button[data-action=coach]")).to_be_visible()
    p.locator(".coach-advice button[data-action=coach]").click()
    expect(p.locator(".origin").first).to_contain_text("Endurance Coach")
    print("PASS Dated pending and morning approval, coach advice never locks", flush=True)
    press(p, "devices")
    press(p, "strap")
    expect(p.locator("#strapInfo")).to_contain_text("117 bpm")
    press(p, "close")
    # This trainer has no Zwift service, so the FTMS slope path below is exercised.
    p.evaluate("testBike.zwift='absent'")
    press(p, "beginPair")
    expect(p.locator("#cue")).to_contain_text("waiting for power")
    # The coach-limited ride still offers the ERG switch.
    expect(p.locator("#ergButton")).to_be_visible()
    assert p.evaluate("testBike.writes") == []
    requested = p.evaluate("testBike.requests.flatMap(r=>r.optionalServices||[])")
    assert 0xFC82 in requested and "00000001-19ca-4651-86e5-fa29dcdd09d1" in requested, requested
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
    # The phone resumes a paused ride. A pause the rider chose does not end by pedalling alone.
    expect(remote.locator("#remPause")).to_be_hidden()
    p.wait_for_timeout(2500)
    expect(p.locator("#hold")).to_be_visible()
    remote.locator("#remResume").click()
    expect(p.locator("#hold")).to_be_hidden()
    expect(remote.locator("#remPause")).to_be_visible()
    expect(remote.locator("#remResume")).to_be_hidden()
    # Stop pedalling: the ride pauses itself after the restart grace, and pedalling carries on.
    expect(p.locator("#power")).to_have_text("110")
    pedal(p, 0, 0)
    p.wait_for_timeout(8000)
    expect(p.locator("#hold")).to_be_hidden()
    expect(p.locator("#hold")).to_contain_text("pedalling to carry on", timeout=12000)
    expect(remote.locator("#remoteStatus")).to_contain_text("pedalling to carry on")
    expect(remote.locator("#remResume")).to_be_visible()
    p.wait_for_timeout(2500)
    expect(p.locator("#hold")).to_be_visible()
    pedal(p)
    expect(p.locator("#hold")).to_be_hidden()
    expect(p.locator("#power")).to_have_text("110")
    print("PASS resume from the phone, auto-pause grace, carry on by pedalling", flush=True)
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
            # Course positions are on by default: the Zürich ride starts near Bürkliplatz.
            assert "<Position><LatitudeDegrees>47.36" in out.read_text()
    p.fill("[name=rpe]", "3")
    p.fill("[name=pain]", "0")
    p.fill("[name=note]", "Felt good <test>")
    p.locator("#feedbackForm [type=submit]").click()
    expect(p.locator(".ride-row")).to_have_count(1)
    press(p, "showRide")
    expect(p.locator("[name=note]")).to_have_value("Felt good <test>")
    press(p, "close")
    # Turning the setting off leaves positions out of the file.
    press(p, "settings")
    p.uncheck("#settingsForm [name=positions]")
    p.locator("#settingsForm [type=submit]").click()
    press(p, "showRide")
    with p.expect_download() as download:
        press(p, "tcx")
    download.value.save_as(folder / "Mapped.tcx")
    assert "<Position>" not in (folder / "Mapped.tcx").read_text()
    press(p, "close")
    press(p, "home")
    # A logged coach session leaves Start in place: ride again as often as you like.
    expect(action(p, "doneToday")).to_be_visible()
    expect(p.locator("h1")).to_have_text("Synthetic test")
    expect(p.locator(".note").first).to_contain_text("You rode")
    expect(p.locator(".coach-advice")).to_contain_text("Ride again if you like")
    assert action(p, "start").count() + action(p, "beginPair").count() == 1
    print("PASS disconnect, reconnect, save, FIT/TCX downloads, ride feedback & history", flush=True)
    test_strava(p, context, app, url)
    press(p, "demo")
    p.wait_for_timeout(1350)
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet")).to_contain_text("Preview only")
    press(p, "close")
    assert len(store.agenda()["history"]) == 1
    coach("rest", "today", "Easy day", "--note", "Take the day off.")
    p.reload()
    expect(p.locator(".coach-advice")).to_contain_text("Coach suggests a rest day today. Take the day off.")
    assert action(p, "start").count() + action(p, "beginPair").count() == 1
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
    # A saved ride can be deleted from the finish screen. Deleting today's coach ride
    # lifts the one-session-per-day block, so a new ride can start.
    press(p, "deleteRide")
    press(p, "deleteConfirmed")
    expect(p.locator("#toast")).to_contain_text("Ride deleted")
    assert store.get_ride(checkpoint["id"]) is None
    expect(p.locator(".ride-row")).to_have_count(3)
    expect(p.locator("button.ride-row").filter(has_text="Recover me")).to_have_count(0)
    agenda = store.agenda()
    if not any(h["workoutId"] == agenda["today"]["id"] for h in agenda["history"]):
        press(p, "home")
        expect(p.locator('[data-action="start"]:visible, [data-action="beginPair"]:visible')).to_have_count(1)
    print(
        "PASS tab interruption, pairing again, no premature command and one continuous saved ride",
        flush=True,
    )
    test_virtual_shifting(p, remote, coach)
    test_erg_switch(p, remote, coach)
    assert len(store.agenda()["history"]) == 3
    assert not errors, errors
    browser.close()
    app.shutdown()
    app.server_close()


def discard(p):
    p.wait_for_timeout(1300)
    press(p, "finish")
    press(p, "discardTest")
    press(p, "discardTest")
    expect(p.locator("#site")).to_be_visible()


GEAR_MSG = "b=>b[0]===4&&b[1]===0x2a"
SLOPE_MSG = "b=>b[0]===4&&b[1]===0x22"


def test_virtual_shifting(p, remote, coach):
    """Zwift virtual gears on the fake KICKR, the setting that turns them off, and both fallbacks."""
    coach("ride", "today", "Virtual gears", "300@120/Spin", "--slot", "5")
    p.reload()
    expect(p.locator("h1")).to_have_text("Virtual gears")
    p.evaluate("testBike.zwrites=[];testBike.writes=[];testBike.zwift='ok'")
    press(p, "beginPair")
    pedal(p, 120)
    wait_packet(p, f"testBike.zwrites.some({GEAR_MSG})")
    expect(p.locator("#gearLabel")).to_have_text("Gear · 24")
    expect(p.locator("#gear")).to_have_text("12")
    z = p.evaluate("testBike.zwrites")
    assert z[0][:8] == [82, 105, 100, 101, 79, 110, 2, 1], z[0]
    slope = next(i for i, b in enumerate(z) if b[:2] == [4, 0x22])
    gear = next(i for i, b in enumerate(z) if b[:2] == [4, 0x2A])
    assert slope < gear, z
    press(p, "up")
    expect(p.locator("#gear")).to_have_text("13")
    # gear 13 is 2.61: 26100 as a varint is F4 CB 01
    wait_packet(p, f"testBike.zwrites.some(b=>({GEAR_MSG})(b)&&b[4]===0xf4&&b[5]===0xcb)")
    expect(remote.locator("#remoteGear")).to_have_text("Gear 13")
    remote.locator("#remUp").click()
    expect(p.locator("#gear")).to_have_text("14")
    expect(remote.locator("#remoteGear")).to_have_text("Gear 14")
    remote.locator("#remCamera").click()
    wait_packet(p, "localStorage.getItem('sihl-camera')==='\"first\"'")
    wait_packet(p, f"testBike.zwrites.some(b=>({GEAR_MSG})(b)&&b[4]===0xa8&&b[5]===0xdc)")
    assert not any(b[0] == 17 for b in p.evaluate("testBike.writes")), "no FTMS slope with virtual gears"
    discard(p)
    print("PASS Zwift greeting, slope before gear, 24 virtual gears from screen and phone, no FTMS slope", flush=True)

    press(p, "settings")
    p.locator("[name=simulatedGears]").check()
    p.locator("#settingsForm [type=submit]").click()
    p.evaluate("testBike.zwrites=[];testBike.writes=[]")
    press(p, "start")
    pedal(p, 118)
    expect(p.locator("#power")).to_have_text("118")
    expect(p.locator("#gearLabel")).to_have_text("Gear")
    expect(p.locator("#gear")).to_have_text("6")
    press(p, "up")
    wait_packet(p, "testBike.writes.some(b=>b[0]===17&&b[3]===50&&b[4]===0)")
    assert not any(b[0] == 4 for b in p.evaluate("testBike.zwrites"))
    discard(p)
    press(p, "settings")
    p.locator("[name=simulatedGears]").uncheck()
    p.locator("#settingsForm [type=submit]").click()
    print("PASS setting forces simulated gears on a Zwift-capable trainer", flush=True)

    p.evaluate("testBike.zwrites=[];testBike.writes=[]")
    press(p, "start")
    pedal(p, 121)
    wait_packet(p, f"testBike.zwrites.some({GEAR_MSG})")
    expect(p.locator("#gearLabel")).to_have_text("Gear · 24")
    p.evaluate("testBike.zwift='reject'")
    press(p, "up")
    press(p, "up")
    expect(p.locator("#gearLabel")).to_have_text("Gear")
    expect(p.locator("#toast")).to_contain_text("Virtual shifting stopped")
    expect(p.locator("#hold")).to_be_hidden()
    gear = int(p.locator("#gear").inner_text())
    assert 1 <= gear <= 18, gear
    pct = round((gear - 6) * 0.5 * 100)
    wait_packet(p, f"testBike.writes.some(b=>b[0]===17&&b[3]==={pct & 255}&&b[4]==={(pct >> 8) & 255})")
    press(p, "down")
    expect(p.locator("#gear")).to_have_text(str(gear - 1))
    discard(p)
    print("PASS rejected virtual gear falls back to FTMS slope mid-ride without a pause", flush=True)

    p.evaluate("testBike.zwift='silent'")
    p.reload()
    p.evaluate("testBike.zwift='silent';testBike.zwrites=[];testBike.writes=[]")
    press(p, "beginPair")
    pedal(p, 117)
    expect(p.locator("#power")).to_have_text("117")
    expect(p.locator("#gearLabel")).to_have_text("Gear")
    expect(p.locator("#gear")).to_have_text("6")
    press(p, "up")
    wait_packet(p, "testBike.writes.some(b=>b[0]===17&&b[3]===50&&b[4]===0)")
    assert not any(b[0] == 4 for b in p.evaluate("testBike.zwrites"))
    discard(p)
    print("PASS unanswered Zwift greeting keeps simulated gears over FTMS", flush=True)


def test_strava(p, context, app, url):
    """Send to Strava against a faked Strava: a refusal, a retry from History, a duplicate, and
    disconnecting and reconnecting from settings. Nothing leaves this machine."""
    from urllib.parse import parse_qs, urlsplit

    fake = {"upload": (403, {"message": "Forbidden", "errors": [{"resource": "Application", "field": "athletes", "code": "limit exceeded"}]}),
            "authorize": [], "scope": "read", "uploads": 0, "trainer": []}

    def start(route):
        # Playwright sees only the first address of a redirect chain: ask the real Viro server where
        # it sends the rider, then answer for Strava as if the rider pressed Authorize.
        location = route.fetch(max_redirects=0).headers["location"]
        assert location.startswith("https://www.strava.com/oauth/authorize?"), location
        q = parse_qs(urlsplit(location).query)
        fake["authorize"].append(q)
        back = f"{url}strava.html?state={q['state'][0]}&code=abcdef0123456789&scope={fake['scope']}"
        route.fulfill(status=302, headers={"Location": back})

    def strava(route):
        req = route.request
        path = urlsplit(req.url).path
        if path == "/oauth/deauthorize":
            return route.fulfill(status=200, json={})
        if path == "/api/v3/uploads" and req.method == "POST":
            fake["uploads"] += 1
            fake["trainer"].append(("upload", b'name="trainer"' in (req.post_data_buffer or b"")))
            assert req.headers["authorization"] == "Bearer acc"
            status, body = fake["upload"]
            return route.fulfill(status=status, json=body)
        if path.startswith("/api/v3/uploads/"):
            return route.fulfill(status=200, json={"id_str": "7", "activity_id": 321, "error": None})
        if path == "/api/v3/activities/321" and req.method == "PUT":
            fake["trainer"].append(("update", b"trainer=" in (req.post_data_buffer or b"")))
            return route.fulfill(status=200, json={"id": 321})
        raise AssertionError("unexpected Strava call " + req.method + " " + req.url)

    context.route("https://www.strava.com/**", strava)
    context.route("**/api/strava/start?*", start)
    app.strava.exchange = lambda form: (200, {"access_token": "acc", "refresh_token": "ref", "expires_at": int(time.time()) + 21600,
                                              "athlete": {"firstname": "Test"}})
    # Today's ride was signed in before Viro recorded scopes; Strava refused it with a 403.
    p.evaluate("localStorage.setItem('viro-strava',JSON.stringify({access:'acc',refresh:'ref',until:Date.now()/1000+3600}))")
    press(p, "history")
    press(p, "showRide")
    with p.expect_request("**/api/strava/report") as reported:
        press(p, "strava")
    assert json.loads(reported.value.post_data)["status"] == 403
    status = p.locator("#stravaStatus")
    expect(status).to_contain_text("Strava refused the upload (403). Strava said: “Forbidden · Application athletes limit exceeded”.")
    expect(action(p, "stravaAgain")).to_have_text("Connect Strava again")
    expect(status.locator("a[href='https://www.strava.com/upload/select']")).to_be_visible()
    expect(action(p, "strava")).to_be_enabled()
    with p.expect_download() as download:
        press(p, "fit")  # the FIT file is never held back
    assert download.value.suggested_filename.endswith(".fit")
    # Strava busy: the same button becomes Try again.
    fake["upload"] = (503, {"message": "Service Unavailable"})
    press(p, "strava")
    expect(status).to_contain_text("Strava is having trouble just now (503)")
    expect(action(p, "strava")).to_have_text("Try again")
    # Retry from History later: the ride goes up and is marked as sent.
    press(p, "close")
    fake["upload"] = (201, {"id_str": "7", "activity_id": None, "error": None})
    press(p, "showRide")
    press(p, "strava")
    expect(status).to_contain_text("Your ride is on Strava as a Virtual Ride.")
    expect(status.locator("a[href='https://www.strava.com/activities/321']")).to_be_visible()
    # The trainer flag is on the upload and the update together, or on neither: a ride with course
    # positions must not carry it (Strava hides the map of a trainer ride). Unit tests pin which.
    sent = fake["trainer"][-2:]
    assert [k for k, _ in sent] == ["upload", "update"] and sent[0][1] == sent[1][1], fake["trainer"]
    expect(p.locator('button[data-action="strava"]')).to_be_disabled()
    expect(p.locator('button[data-action="strava"]')).to_have_text("On Strava")
    # This browser forgot it was sent; Strava says duplicate: that is a success, not an error.
    p.evaluate("localStorage.removeItem('viro-strava-sent')")
    press(p, "close")
    press(p, "showRide")
    fake["upload"] = (400, {"id_str": "8", "error": "viro.fit duplicate of <a href='/activities/321'>Viro: Zürich</a>", "activity_id": None})
    press(p, "strava")
    expect(status).to_contain_text("This ride is already on Strava.")
    expect(status.locator("a[href='https://www.strava.com/activities/321']")).to_be_visible()
    press(p, "close")
    # Settings: disconnect, then reconnect. Unticking the upload box is caught on the way back.
    press(p, "settings")
    account = p.locator("#stravaAccount")
    expect(account).to_contain_text("Strava: connected.")
    press(p, "stravaDisconnect")
    expect(account).to_contain_text("Disconnected. Strava no longer lets Viro upload for you.")
    expect(account).to_contain_text("not connected on this device")
    press(p, "stravaConnect")
    expect(account).to_contain_text("Strava did not give Viro permission to upload.")
    q = fake["authorize"][-1]
    assert q["approval_prompt"] == ["force"] and q["scope"] == ["read,activity:write,activity:read_all"], q
    assert q["redirect_uri"] == [url + "strava.html"], q
    fake["scope"] = "read,activity:write"
    press(p, "stravaConnect")
    expect(account).to_contain_text("Strava: connected as Test.")
    assert p.evaluate("JSON.parse(localStorage.getItem('viro-strava')).scope") == "read,activity:write"
    p.locator("#settingsForm [type=submit]").click()
    press(p, "home")
    context.unroute("https://www.strava.com/**")
    context.unroute("**/api/strava/start?*")
    print("PASS Strava: a 403 in Strava's words, retry from History, duplicate, disconnect and reconnect", flush=True)


def writes_since(p, n, key="writes"):
    return p.evaluate(f"testBike.{key}.slice({n})")


def test_erg_switch(p, remote, coach):
    """The rider's ERG switch: free ride with virtual gears, phone and E key, then a workout on FTMS slope."""
    p.evaluate("testBike.zwift='ok'")
    p.reload()
    p.evaluate("testBike.zwift='ok';testBike.zwrites=[];testBike.writes=[]")
    press(p, "workouts")
    p.locator('[data-action="selectWorkout"][data-id="open"]').click()
    press(p, "beginPair")
    pedal(p, 143)
    wait_packet(p, f"testBike.zwrites.some({GEAR_MSG})")
    expect(p.locator("#gearLabel")).to_have_text("Gear · 24")
    expect(p.locator("#ergState")).to_have_text("off")
    expect(p.locator("#targetRow")).to_be_hidden()
    p.wait_for_timeout(1500)
    n, nz = len(p.evaluate("testBike.writes")), len(p.evaluate("testBike.zwrites"))
    press(p, "erg")
    expect(p.locator("#ergState")).to_have_text("on")
    expect(p.locator("#ergButton")).to_have_attribute("aria-pressed", "true")
    expect(p.locator("#modeLabel")).to_have_text("ERG")
    expect(p.locator("#gearLabel")).to_have_text("Target")
    expect(p.locator("#gear")).to_have_text("145 W")
    expect(p.locator("#target")).to_have_text("145")
    wait_packet(p, f"testBike.writes.slice({n}).some(b=>b[0]===5&&b[1]===145&&b[2]===0)", 12)
    w = writes_since(p, n)
    codes = [b[0] for b in w]
    # Released (level, pause) before ERG takes over, and the Zwift gear dropped to the easiest.
    assert codes.index(8) < codes.index(7) < codes.index(5), w
    assert not any(b[0] == 17 for b in w[codes.index(7):]), w
    z = writes_since(p, nz, "zwrites")
    assert any(b[:2] == [4, 0x2A] for b in z), z
    gear_reset = max(i for i, b in enumerate(z) if b[:2] == [4, 0x2A])
    assert not any(b[0] == 4 for b in z[gear_reset + 1:]), "no Zwift commands in ERG"
    press(p, "up")
    expect(p.locator("#gear")).to_have_text("150 W")
    wait_packet(p, "testBike.writes.some(b=>b[0]===5&&b[1]===150)")
    expect(remote.locator("#remoteGear")).to_have_text("ERG 150 W")
    expect(remote.locator("#remErgState")).to_have_text("on")
    remote.locator("#remUp").click()
    expect(p.locator("#gear")).to_have_text("155 W")
    wait_packet(p, "testBike.writes.some(b=>b[0]===5&&b[1]===155)")
    print("PASS ERG on in a free ride: release, start at recent power, 5 W steps from screen and phone", flush=True)

    n, nz = len(p.evaluate("testBike.writes")), len(p.evaluate("testBike.zwrites"))
    remote.locator("#remErg").click()
    expect(p.locator("#ergState")).to_have_text("off")
    expect(p.locator("#gearLabel")).to_have_text("Gear · 24")
    expect(p.locator("#targetRow")).to_be_hidden()
    gear = int(p.locator("#gear").inner_text())
    assert gear <= 12, gear
    wait_packet(p, f"testBike.zwrites.slice({nz}).some({GEAR_MSG})")
    w = writes_since(p, n)
    assert [b[0] for b in w][:3] == [17, 8, 7], w
    assert not any(b[0] == 5 for b in w), w
    press(p, "up")
    expect(p.locator("#gear")).to_have_text(str(gear + 1))
    expect(remote.locator("#remErgState")).to_have_text("off")
    expect(remote.locator("#remoteGear")).to_have_text(f"Gear {gear + 1}")
    p.keyboard.press("e")
    expect(p.locator("#ergState")).to_have_text("on")
    expect(p.locator("#gear")).to_have_text("145 W")
    expect(p.locator("#hold")).to_be_hidden()
    discard(p)
    print("PASS ERG off from the phone back to an easy virtual gear, shifting, E key", flush=True)

    coach("ride", "today", "ERG switch", "300@140/Steady", "--slot", "6")
    p.evaluate("testBike.zwift='absent'")
    p.reload()
    p.evaluate("testBike.zwift='absent';testBike.zwrites=[];testBike.writes=[]")
    expect(p.locator("h1")).to_have_text("ERG switch")
    press(p, "beginPair")
    pedal(p, 128)
    expect(p.locator("#modeLabel")).to_have_text("Flat road")
    expect(p.locator("#ergState")).to_have_text("off")
    expect(p.locator("#target")).to_have_text("140")
    wait_packet(p, "testBike.writes.some(b=>b[0]===17)")
    n = len(p.evaluate("testBike.writes"))
    press(p, "erg")
    expect(p.locator("#gearLabel")).to_have_text("Adjust")
    wait_packet(p, f"testBike.writes.slice({n}).some(b=>b[0]===5&&b[1]===140)", 12)
    press(p, "up")
    expect(p.locator("#gear")).to_have_text("+5 W")
    expect(p.locator("#target")).to_have_text("145")
    wait_packet(p, "testBike.writes.some(b=>b[0]===5&&b[1]===145)")
    # Pause and resume keep ERG.
    press(p, "pause")
    expect(p.locator("#hold")).to_be_visible()
    n = len(p.evaluate("testBike.writes"))
    wait_packet(p, "testBike.writes.some(b=>b[0]===8&&b[1]===2)")
    press(p, "resume")
    wait_packet(p, f"testBike.writes.slice({n}).some(b=>b[0]===5)", 12)
    expect(p.locator("#ergState")).to_have_text("on")
    n = len(p.evaluate("testBike.writes"))
    press(p, "erg")
    expect(p.locator("#gearLabel")).to_have_text("Gear")
    expect(p.locator("#target")).to_have_text("145")
    wait_packet(p, f"testBike.writes.slice({n}).some(b=>b[0]===7)")
    gear = int(p.locator("#gear").inner_text())
    press(p, "up")
    pct = round((gear + 1 - 6) * 0.5 * 100)
    wait_packet(p, f"testBike.writes.slice({n}).some(b=>b[0]===17&&b[3]==={pct & 255}&&b[4]==={(pct >> 8) & 255})")
    assert not any(b[0] == 4 for b in p.evaluate("testBike.zwrites"))
    discard(p)
    # A new ride starts in its own mode again.
    press(p, "start")
    pedal(p, 120)
    expect(p.locator("#modeLabel")).to_have_text("Flat road")
    expect(p.locator("#ergState")).to_have_text("off")
    discard(p)
    print("PASS ERG in a workout on FTMS: step target, bias, pause/resume, off keeps target as guidance", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        test_all(playwright, Path(tmp))
