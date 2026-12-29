"""End-to-end test with a simulated KICKR, real Chromium and isolated Viro storage.

Run with Python 3.10+ and Playwright. Does not use the personal server or health store.
"""

import json
import os
import re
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
    # The phone carries on what the phone paused.
    expect(remote.locator("#remPause")).to_be_hidden()
    remote.locator("#remResume").click()
    expect(p.locator("#hold")).to_be_hidden()
    p.evaluate("testBike.hr=141")
    expect(p.locator("#alert")).to_contain_text("heart rate")
    p.evaluate("testBike.hr=118")
    # A dropped trainer comes back by itself, and the ride with it: the rider never stopped pedalling.
    p.evaluate("testBike.disconnect()")
    expect(p.locator("#hold")).to_contain_text("Reconnecting")
    expect(p.locator("#hold")).to_be_hidden()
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
    # As in the Viro app, what the rider paired before the reload is still known. No list of devices opens for it.
    expect(action(p, "beginPair")).to_have_text("Reconnect trainer")
    press(p, "devices")
    expect(p.locator(".device-row").first).to_contain_text("KICKR CORE test")
    expect(action(p, "trainer")).to_have_text("Reconnect")
    expect(action(p, "newTrainer")).to_have_text("Choose another trainer")
    press(p, "close")
    press(p, "beginPair")
    expect(action(p, "start")).to_be_visible()
    assert p.evaluate("testBike.requests.length") == 0
    press(p, "start")
    pedal(p)
    wait_packet(p, "testBike.writes.some(b=>b[0]===5)")
    p.evaluate("testBike.drop=true")
    expect(p.locator("#hold")).to_contain_text("Power signal lost")
    p.evaluate("testBike.drop=false")
    expect(p.locator("#hold")).to_be_hidden()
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
    # An imported course stays until the rider removes it. The same track twice is one course.
    for name, buffer in ((b"Lake &lt;img&gt;", gpx), (b"Hill", gpx.replace(b"510", b"560")), (b"Hill", gpx.replace(b"510", b"560"))):
        p.locator("#gpxFile").set_input_files(
            dict(name="Lake.gpx", mimeType="application/gpx+xml", buffer=buffer.replace(b"Lake &lt;img&gt;", name))
        )
        expect(p.locator("#dialogTitle")).to_have_text(name.decode().replace("&lt;", "<").replace("&gt;", ">"))
        assert p.locator("#dialogTitle img").count() == 0
        press(p, "close")
    own = p.locator(".route-card").filter(has_text="Your GPX").locator("strong")
    expect(own).to_have_text(["Lake <img>", "Hill"])
    p.reload()
    expect(own).to_have_text(["Lake <img>", "Hill"])
    expect(p.locator(".route-card[aria-pressed=true] strong")).to_have_text("Hill")
    press(p, "removeCourse")
    press(p, "close")
    expect(own).to_have_count(2)
    press(p, "removeCourse")
    press(p, "dropCourse")
    expect(own).to_have_text(["Lake <img>"])
    expect(p.locator(".route-card[aria-pressed=true] strong")).to_have_text("Zürich Lakefront")
    assert action(p, "removeCourse").count() == 0
    p.reload()
    expect(own).to_have_text(["Lake <img>"])
    own.click()
    own.click()
    press(p, "removeCourse")
    expect(p.locator("#sheet")).to_contain_text("Remove Lake <img> from this browser?")
    press(p, "dropCourse")
    expect(own).to_have_count(0)
    print("PASS QR, review timeline, GPX courses kept until removed, ZWO round-trip and XML escaping", flush=True)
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
    test_keep_riding(p, remote, coach)
    test_every_button(p, remote, coach)
    assert len(store.agenda()["history"]) == 6
    test_start_from_phone(p, remote, coach)
    assert len(store.agenda()["history"]) == 8
    test_ride_panel(new_page(), url)
    test_ramp_test(browser, url, store)
    test_way_back(browser, url, store)
    test_ghost(browser, url, store)
    assert len(store.agenda()["history"]) == 11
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


def bars(p, bit):
    p.evaluate(f"testBike.press({bit})")


def paused(p, text, timeout=5000):
    expect(p.locator("#hold")).to_contain_text(text, timeout=timeout)


def riding(p, timeout=5000):
    expect(p.locator("#hold")).to_be_hidden(timeout=timeout)
    expect(p.locator("#cue")).not_to_contain_text("Pedal to start")  # the clock runs again


def test_keep_riding(p, remote, coach):
    """Pauses, dropped devices and refused commands, without the rider ever reaching for the screen."""
    coach("ride", "today", "Keep riding", "900@150/Steady", "--slot", "7")
    p.evaluate("testBike.zwift='absent'")
    p.reload()
    p.evaluate("testBike.zwift='absent'")
    expect(p.locator("h1")).to_have_text("Keep riding")
    press(p, "devices")
    press(p, "strap")
    expect(p.locator("#strapInfo")).to_contain_text("bpm")
    press(p, "close")
    press(p, "beginPair")
    pedal(p, 150)
    wait_packet(p, "testBike.writes.some(b=>b[0]===17)")
    # A pause the rider chose waits for the rider, however hard they pedal.
    expect(remote.locator("#remoteTitle")).to_contain_text("Keep riding")  # the phone looks every 850 ms
    remote.locator("#remPause").click()
    paused(p, "Paused from your phone")
    expect(remote.locator("#remoteStatus")).to_have_text("Paused from your phone.")
    p.wait_for_timeout(3000)
    expect(p.locator("#hold")).to_be_visible()
    remote.locator("#remResume").click()
    riding(p)
    # Stop pedalling. The first ten seconds after a start never pause; after that it takes six seconds.
    expect(p.locator("#power")).to_have_text("150")
    pedal(p, 0, 0)
    p.wait_for_timeout(8000)
    riding(p)
    paused(p, "Auto-paused. Pedal to carry on.", 12000)
    expect(remote.locator("#remoteStatus")).to_have_text("Auto-paused. Pedal to carry on.")
    expect(remote.locator("#remResume")).to_be_enabled()
    p.wait_for_timeout(2500)
    expect(p.locator("#hold")).to_be_visible()
    pedal(p, 151)
    riding(p)
    expect(p.locator("#power")).to_have_text("151")
    print("PASS ten seconds to get going, carry on by pedalling, a chosen pause waits for the rider", flush=True)

    # Out of range on a climb: Viro keeps asking, says so on both screens, and eases the trainer before anything else.
    p.evaluate("testBike.writes=[]")
    press(p, "up")
    wait_packet(p, "testBike.writes.some(b=>b[0]===17&&b[3]===50)")
    p.evaluate("testBike.writes=[];testBike.away.add('trainer');testBike.disconnect()")
    paused(p, "Reconnecting")
    paused(p, "it may hold its last resistance")
    expect(p.locator("#power")).to_have_text("–")
    expect(remote.locator("#remoteStatus")).to_have_text("Reconnecting to the trainer…")
    expect(remote.locator("#remResume")).to_be_disabled()
    # Changing one's mind in the browser's device list must not end the attempts.
    p.evaluate("testBike.cancel=true")
    press(p, "repair")
    paused(p, "Nothing paired")
    paused(p, "Reconnecting")
    p.evaluate("testBike.cancel=false;testBike.away.clear()")
    riding(p, 9000)
    wait_packet(p, "testBike.writes.length>=5")
    writes = p.evaluate("testBike.writes")
    assert writes[:3] == [[0], [17, 0, 0, 0, 0, 32, 11], [8, 2]], writes
    assert writes[3] == [7], writes
    # The same after picking it by hand: one ride, no second pause card.
    p.evaluate("testBike.away.add('trainer');testBike.disconnect()")
    paused(p, "Reconnecting")
    p.wait_for_timeout(2500)
    p.evaluate("testBike.away.clear()")
    press(p, "repair")
    riding(p)
    p.wait_for_timeout(3500)
    riding(p)
    # Control Center opens over the iPad app, which then refuses every command. It passes, so pedalling is enough.
    p.evaluate("testBike.writes=[];testBike.covered=true")
    p.keyboard.press("ArrowUp")
    paused(p, "Reconnecting")
    paused(p, "Viro has to be in front to reach the trainer.")
    assert p.evaluate("testBike.writes") == []
    p.evaluate("testBike.covered=false")
    riding(p, 9000)
    wait_packet(p, "testBike.writes.length>=4")
    writes = p.evaluate("testBike.writes")
    assert writes[:4] == [[0], [17, 0, 0, 0, 0, 32, 11], [8, 2], [7]], writes
    print("PASS a trainer out of range comes back eased, by itself or by hand, and the ride carries on", flush=True)

    # The heart-rate strap comes back too, without a pause.
    p.evaluate("testBike.disconnect('strap')")
    expect(p.locator("#toast")).to_contain_text("Heart-rate strap disconnected. Reconnecting…")
    expect(p.locator("#toast")).to_contain_text("Heart-rate strap reconnected.")
    expect(p.locator("#heart")).not_to_have_text("–")
    riding(p)
    # A refused command stops the ride until the rider asks for another try, which is a fresh connection.
    p.evaluate("testBike.decline=17")
    p.keyboard.press("ArrowUp")
    paused(p, "Another app has control")
    expect(action(p, "resume")).to_have_text("Try again")
    p.wait_for_timeout(3000)
    expect(p.locator("#hold")).to_be_visible()
    p.evaluate("testBike.decline=null")
    press(p, "resume")
    riding(p, 9000)
    # Or the rider goes on with sensors only: no more commands.
    p.evaluate("testBike.decline=17")
    p.keyboard.press("ArrowUp")
    paused(p, "Another app has control")
    p.evaluate("testBike.decline=null")
    press(p, "observe")
    riding(p)
    expect(p.locator("#modeLabel")).to_have_text("Sensors only")
    n = len(p.evaluate("testBike.writes"))
    p.wait_for_timeout(1500)
    assert len(p.evaluate("testBike.writes")) == n
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#sheet[open]")).to_contain_text("Saved to your coach")
    press(p, "close")
    print("PASS the strap returns, a refused command offers another try or sensors only", flush=True)

    # With the setting off, only Resume ends a pause.
    press(p, "settings")
    p.locator("[name=autoResume]").uncheck()
    p.locator("#settingsForm [type=submit]").click()
    press(p, "home")
    press(p, "start")
    pedal(p, 140)
    expect(p.locator("#power")).to_have_text("140")
    p.evaluate("testBike.drop=true")
    paused(p, "Power signal lost. Check the connection and resume.", 7000)
    p.evaluate("testBike.drop=false")
    p.wait_for_timeout(3000)
    expect(p.locator("#hold")).to_be_visible()
    press(p, "resume")
    riding(p)
    discard(p)
    press(p, "settings")
    p.locator("[name=autoResume]").check()
    p.locator("#settingsForm [type=submit]").click()
    print("PASS carrying on by pedalling can be switched off", flush=True)


def test_every_button(p, remote, coach):
    """The Zwift Ride buttons, the keys and the phone, each doing what the Controls screen says."""
    coach("ride", "today", "Every button", "600@150/First", "600@170/Second", "--slot", "8")
    p.reload()
    p.evaluate("testBike.zwift='absent'")
    expect(p.locator("h1")).to_have_text("Every button")
    # At home the Controls screen shows which button Viro heard, so riders can check their own bars.
    press(p, "devices")
    press(p, "bars")
    expect(action(p, "bars")).to_have_text("Disconnect")
    press(p, "controls")
    expect(p.locator(".controls tbody tr")).to_have_count(p.evaluate("import('./actions.mjs').then(m=>m.ACTIONS.length)"))
    bars(p, 0x20)
    expect(p.locator("#controlHeard")).to_have_text("B: switch ERG on or off.")
    expect(p.locator(".controls tr.heard")).to_have_attribute("data-control", "erg")
    bars(p, 0x4000)
    expect(p.locator("#controlHeard")).to_have_text("Orange button: finish and save.")
    bars(p, 0x8000)
    expect(p.locator("#controlHeard")).to_have_text("On/off button: Viro leaves this one alone.")
    expect(p.locator(".controls tr.heard")).to_have_count(0)
    press(p, "close")
    press(p, "beginPair")
    pedal(p, 150)
    expect(p.locator("#power")).to_have_text("150")
    expect(p.locator("#target")).to_have_text("150")

    bars(p, 0x3000)  # both right shifters at once are one shift
    expect(p.locator("#gear")).to_have_text("7")
    p.wait_for_timeout(250)
    bars(p, 0x100)
    expect(p.locator("#gear")).to_have_text("6")
    bars(p, 0x2)
    expect(p.locator("#target")).to_have_text("155")
    expect(p.locator("#gear")).to_have_text("6")
    bars(p, 0x8)
    expect(p.locator("#target")).to_have_text("150")
    view = p.evaluate("localStorage.getItem('sihl-camera')")
    bars(p, 0x40)
    wait_packet(p, f"localStorage.getItem('sihl-camera')!=={json.dumps(view)}")
    bars(p, 0x80)
    expect(p.locator("#ride.clean")).to_have_count(1)
    expect(remote.locator("#remPanels")).to_contain_text("Show panels")
    cues = p.locator('#ride [data-action="audio"]').get_attribute("aria-pressed")
    bars(p, 0x1)
    expect(p.locator('#ride [data-action="audio"]')).not_to_have_attribute("aria-pressed", cues)
    # A pauses and carries on. The panels come back for the pause and hide again after it.
    bars(p, 0x10)
    paused(p, "Ride paused")
    expect(p.locator("#ride.clean")).to_have_count(0)
    paused(p, "A carries on")
    bars(p, 0x10)
    riding(p)
    expect(p.locator("#ride.clean")).to_have_count(1)
    bars(p, 0x80)
    expect(p.locator("#ride.clean")).to_have_count(0)
    bars(p, 0x20)
    expect(p.locator("#ergState")).to_have_text("on")
    wait_packet(p, "testBike.writes.some(b=>b[0]===5)", 12)
    bars(p, 0x20)
    expect(p.locator("#ergState")).to_have_text("off")
    # The next step takes two presses, and leaves the rest of the panel alone.
    expect(p.locator("#stepLabel")).to_have_text("First")
    bars(p, 0x4)
    expect(p.locator("#toast")).to_contain_text("Press again to go to the next step")
    p.wait_for_timeout(300)
    expect(p.locator("#stepLabel")).to_have_text("First")
    bars(p, 0x4)
    expect(p.locator("#stepLabel")).to_have_text("Second")
    for part in ("#rideTime", "#intervalLeft", "#limitText", ".interval .blocks"):
        expect(p.locator(part)).to_have_count(1)
    expect(p.locator("#target")).to_have_text("170")
    expect(remote.locator("#remSkip")).to_be_disabled()
    bars(p, 0x8000)
    # Handlebars that drop come back, and work again.
    p.evaluate("testBike.disconnect('bars')")
    expect(p.locator("#toast")).to_contain_text("Handlebars reconnected.")
    gear = int(p.locator("#gear").inner_text())
    bars(p, 0x100)
    expect(p.locator("#gear")).to_have_text(str(gear - 1))
    riding(p)
    print("PASS every Zwift Ride button, on the Controls screen and in a ride, and bars that reconnect", flush=True)

    # Keys: the same list.
    p.keyboard.press(" ")
    paused(p, "Ride paused")
    p.keyboard.press(" ")
    riding(p)
    p.keyboard.press("?")
    expect(p.locator("#dialogTitle")).to_have_text("Controls")
    p.keyboard.press("h")  # keys rest while the list is open
    expect(p.locator("#ride.clean")).to_have_count(0)
    p.keyboard.press("Escape")
    expect(p.locator("#sheet")).to_be_hidden()
    riding(p)
    p.keyboard.press("Escape")
    paused(p, "Ride paused")
    p.keyboard.press("Escape")  # Esc never carries on
    p.wait_for_timeout(300)
    expect(p.locator("#hold")).to_be_visible()
    p.keyboard.press(" ")
    riding(p)
    p.keyboard.press("q")
    expect(p.locator("#toast")).to_contain_text("Press again to finish and save the ride")
    riding(p)
    p.wait_for_timeout(4200)  # one press is forgotten after four seconds
    # Leaving the page lets the trainer go before the browser asks. A rider who stays just pedals on.
    p.evaluate("testBike.writes=[];dispatchEvent(new Event('beforeunload',{cancelable:true}))")
    paused(p, "You were about to leave Viro. Pedal to carry on.")
    wait_packet(p, "testBike.writes.length>1")
    assert p.evaluate("testBike.writes.slice(0,2)") == [[17, 0, 0, 0, 0, 32, 11], [8, 2]]
    riding(p)

    # The phone has the ride's controls too. Finishing asks on the phone, not on the bike.
    remote.locator("#remPanels").click()
    expect(p.locator("#ride.clean")).to_have_count(1)
    expect(remote.locator("#remPanels")).to_contain_text("Show panels")
    remote.locator("#remPanels").click()
    expect(p.locator("#ride.clean")).to_have_count(0)
    state = remote.locator("#remCuesState").inner_text()
    remote.locator("#remCues").click()
    expect(remote.locator("#remCuesState")).not_to_have_text(state)
    remote.locator("#remFinish").click()
    expect(remote.locator("#remAsk")).to_contain_text("Finish and save this ride?")
    expect(remote.locator("#remPause")).to_be_hidden()
    remote.locator("#remFinishNo").click()
    expect(remote.locator("#remPause")).to_be_visible()
    riding(p)
    remote.locator("#remFinish").click()
    remote.locator("#remFinishYes").click()
    expect(p.locator("#sheet[open]")).to_contain_text("Saved to your coach")
    expect(remote.locator("#homeTitle")).to_have_text("Ride ended")
    expect(remote.locator("#homeText")).to_contain_text("Saved: ")
    assert p.evaluate("testBike.writes.at(-1)") == [8, 1]
    press(p, "close")
    print("PASS the same list on keys and phone, release before leaving, finish from the phone", flush=True)

    # Finish from the bars, and close the page during a ride: release first, then the link.
    press(p, "home")
    press(p, "start")
    pedal(p, 131)
    expect(p.locator("#power")).to_have_text("131")
    p.wait_for_timeout(1600)
    p.evaluate("testBike.writes=[];dispatchEvent(new Event('pagehide'))")
    wait_packet(p, "testBike.writes.some(b=>b[0]===8&&b[1]===1)")
    wait_packet(p, "!testBike.connected()")
    codes = [b[0] for b in p.evaluate("testBike.writes")]
    assert codes[0] == 17 and not {5, 7} & set(codes), codes
    # A page that stays after all still ends its ride from the bars.
    bars(p, 0x400)
    expect(p.locator("#toast")).to_contain_text("Press again to finish")
    bars(p, 0x4000)
    expect(p.locator("#sheet[open]")).to_contain_text("Saved to your coach")
    expect(remote.locator("#homeTitle")).to_have_text("Ride ended")
    print("PASS closing the page releases the trainer before the link, finish from the bars", flush=True)


def test_start_from_phone(p, remote, coach):
    """Choose and start rides on the phone. The rider screen is touched once, to choose the trainer."""
    coach("ride", "today", "From the phone", "600@150/Steady", "--slot", "9")
    p.evaluate("localStorage.removeItem('sihl-route');localStorage.removeItem('sihl-trainer')")
    p.reload()
    p.evaluate("testBike.zwift='absent'")
    expect(p.locator("h1")).to_have_text("From the phone")
    # The closed page has left the phone at once: a button pressed for it would be lost.
    # No trainer yet: the phone can choose, but not start, and says what is missing.
    expect(remote.locator("#homeTitle")).to_have_text("Connect the trainer")
    expect(remote.locator("#homeTrainer")).to_have_text("No trainer connected")
    expect(remote.locator("#homeStart")).to_be_disabled()
    expect(remote.locator("#homeWorkout option:checked")).to_have_text("From the phone · 10 min")
    remote.locator("#homeWorkout").select_option("aerobic")
    expect(p.locator("h1")).to_have_text("Lake endurance")
    expect(remote.locator("#homeAbout")).to_contain_text("45 min · ")
    remote.locator("#homeCourse").select_option("buchenegg")
    expect(p.locator('.route-card[aria-pressed="true"]')).to_have_attribute("data-id", "buchenegg")
    remote.locator("#homeMode").select_option("erg")
    expect(p.locator(".settings-bar")).to_contain_text("ERG")
    # The choice holds on the phone too, and a free ride has no targets for ERG.
    p.wait_for_timeout(2500)
    expect(remote.locator("#homeWorkout")).to_have_value("aerobic")
    expect(remote.locator("#homeCourse")).to_have_value("buchenegg")
    expect(remote.locator("#homeMode")).to_have_value("erg")
    remote.locator("#homeWorkout").select_option("open")
    expect(p.locator("h1")).to_have_text("Free ride")
    expect(remote.locator("#homeMode")).to_have_value("terrain")
    expect(remote.locator("#homeMode option")).to_have_text(["Flat road", "Terrain", "Sensors only"])
    remote.locator("#homeWorkout").select_option("ramp")
    expect(p.locator("h1")).to_have_text("Ramp test")
    expect(remote.locator("#homeMode")).to_have_value("erg")
    # Pair once on the rider screen. A panel left open there is no obstacle, and nothing is sent before pedalling.
    press(p, "devices")
    press(p, "trainer")
    expect(remote.locator("#homeTrainer")).to_have_text("KICKR CORE test connected")
    expect(remote.locator("#homeTitle")).to_have_text("Choose your ride")
    remote.locator("#homeStart").click()
    expect(p.locator("#cue")).to_contain_text("Pedal to start")
    expect(remote.locator("#remoteStatus")).to_have_text("Pedal to start")
    expect(remote.locator("#remoteTitle")).to_contain_text("Ramp test")
    p.wait_for_timeout(1200)
    assert p.evaluate("testBike.writes") == []
    pedal(p, 160)
    expect(p.locator("#power")).to_have_text("160")
    # The button to the next step says what it does in a test: on to the ramp, then the end of it.
    for label, step in (("Next step", "Step 1"), ("End the test", "Cool-down")):
        expect(remote.locator("#remSkipText")).to_have_text(label)
        remote.locator("#remSkip").click()
        expect(remote.locator("#remSkipText")).to_have_text("Tap again")
        remote.locator("#remSkip").click()
        expect(p.locator("#stepLabel")).to_have_text(step)
    remote.locator("#remFinish").click()
    remote.locator("#remFinishYes").click()
    expect(remote.locator("#homeTitle")).to_have_text("Ride ended")
    expect(remote.locator("#homeText")).to_contain_text("Saved: ")
    print("PASS choose a workout, course and mode on the phone, start there, saved when finished", flush=True)

    # Straight on to the next one. A note typed on the rider screen is not the phone's to throw away.
    p.locator("#feedbackForm [name=note]").fill("Legs felt good")
    remote.locator("#homeStart").click()
    expect(remote.locator("#homeText")).to_have_text("Save or close what is open on the rider screen first.")
    expect(p.locator("#feedbackForm [name=note]")).to_have_value("Legs felt good")
    p.locator("#feedbackForm [type=submit]").click()
    expect(p.locator("#toast")).to_contain_text("Ride feedback saved")
    remote.locator("#homeWorkout").select_option("open")
    expect(p.locator("h1")).to_have_text("Free ride")
    # The trainer and the handlebars fall asleep between rides. Starting brings both back, without the browser's
    # device list.
    press(p, "devices")
    press(p, "bars")
    expect(action(p, "bars")).to_have_text("Disconnect")
    press(p, "close")
    asked = p.evaluate("testBike.requests.length")
    pedal(p, 0, 0)
    p.evaluate("testBike.disconnect('bars')")
    p.evaluate("testBike.writes=[];testBike.away.add('trainer');testBike.disconnect()")
    expect(remote.locator("#homeTitle")).to_have_text("Reconnect the trainer")
    expect(remote.locator("#homeStart")).to_have_text("Reconnect and start")
    remote.locator("#homeStart").click()
    expect(remote.locator("#homeText")).to_contain_text("Bluetooth lost the device")
    p.evaluate("testBike.away.clear()")
    expect(remote.locator("#homeStart")).to_be_enabled()
    remote.locator("#homeWorkout").select_option("recovery")
    expect(p.locator("h1")).to_have_text("Easy spin")
    remote.locator("#homeStart").click()
    expect(remote.locator("#remoteTitle")).to_contain_text("Easy spin")
    expect(remote.locator("#remoteStatus")).to_have_text("Pedal to start")
    assert p.evaluate("testBike.requests.length") == asked
    assert p.evaluate("testBike.writes") == []
    pedal(p, 120)
    expect(p.locator("#power")).to_have_text("120")
    expect(p.locator("#toast")).to_contain_text("Handlebars reconnected.")
    gear = int(p.locator("#gear").inner_text())
    bars(p, 0x100)
    expect(p.locator("#gear")).to_have_text(str(gear - 1))
    p.wait_for_timeout(1500)
    remote.locator("#remFinish").click()
    remote.locator("#remFinishYes").click()
    expect(remote.locator("#homeTitle")).to_have_text("Ride ended")
    print("PASS the next ride from the phone: an unsaved note is safe, sleeping devices come back", flush=True)

    # A refusal reaches the phone in words: the coach changed the plan, and a session that was cut off earlier.
    pedal(p, 0, 0)
    coach("ride", "today", "Changed", "600@140/Steady", "--slot", "9")
    remote.locator("#homeStart").click()
    expect(remote.locator("#homeText")).to_contain_text("The plan changed.")
    expect(p.locator("h1")).to_have_text("Changed")
    expect(remote.locator("#homeWorkout option:checked")).to_have_text("Changed · 10 min")
    remote.locator("#homeStart").click()
    expect(p.locator("#cue")).to_contain_text("Pedal to start")
    pedal(p, 141)
    expect(p.locator("#power")).to_have_text("141")
    p.wait_for_timeout(1500)
    remote.locator("#remPause").click()
    p.wait_for_function(
        "async()=> (await (await import('/data.mjs')).localRides()).some(r=>r.state==='interrupted')"
    )
    p.once("dialog", lambda d: d.accept())
    p.reload()
    p.evaluate("testBike.zwift='absent'")
    expect(p.locator("h1")).to_have_text("Changed")
    # Where the trainer is still known after a reload, as in the Viro app, the phone can start at once.
    expect(remote.locator("#homeTitle")).to_have_text("Reconnect the trainer")
    expect(remote.locator("#homeStart")).to_be_enabled()
    press(p, "devices")
    press(p, "trainer")
    expect(remote.locator("#homeTitle")).to_have_text("Choose your ride")
    remote.locator("#homeStart").click()
    expect(remote.locator("#homeText")).to_have_text("You started this session earlier. Resume that ride or save it first.")
    expect(action(p, "recover")).to_be_visible()
    press(p, "discardLocal")
    press(p, "discardConfirmed")
    # Switched off in Ride settings, the phone gets nothing.
    press(p, "settings")
    p.locator("[name=mirror]").uncheck()
    p.locator("#settingsForm [type=submit]").click()
    expect(remote.locator("#remoteWait")).to_be_visible()
    expect(remote.locator("#remoteHome")).to_be_hidden()
    press(p, "settings")
    p.locator("[name=mirror]").check()
    p.locator("#settingsForm [type=submit]").click()
    expect(remote.locator("#remoteHome")).to_be_visible()
    print("PASS refusals in words on the phone, and nothing at all with the phone remote off", flush=True)


# Phones both ways up, tablets, laptops, a wide screen.
SCREENS = """360x640 375x667 390x844 430x932 768x1024 834x1194 640x360 667x375 736x414 812x375 844x390 932x430
1024x768 1080x810 1112x834 1194x834 1280x720 1440x900 1512x982 1920x1080"""
PANEL = """() => {
  const wrong = [], box = (e) => e.getBoundingClientRect(), deck = box(document.querySelector('.deck'));
  if (deck.bottom > innerHeight || deck.right > innerWidth) wrong.push('panel off the screen');
  for (const e of document.querySelectorAll('.deck button')) {
    const b = box(e);
    if (b.left < deck.left + 3 || b.right > deck.right - 3) wrong.push(e.dataset.action + ' outside the panel');
    if (e.classList.contains('round') && Math.abs(b.width - b.height) > 0.5) wrong.push(e.dataset.action + ' not round');
    if (b.width < 36 || b.height < 36) wrong.push(e.dataset.action + ' too small');
  }
  const note = box(document.getElementById('toast'));
  if (!note.width || note.bottom > deck.top || note.top < 0) wrong.push('message over the panel');
  for (const id of ['power', 'wkg', 'heart', 'target', 'rideTime', 'gear']) {
    const e = document.getElementById(id), b = box(e), cell = box(e.closest('.readout, .interval, .gear-controls'));
    if (!b.width || b.left < cell.left || b.right > cell.right) wrong.push(id + ' does not fit');
  }
  return wrong;
}"""


def test_ride_panel(p, url):
    """The controls and the numbers people ride to stay on the panel, from a small phone to a wide screen."""
    p.goto(url)
    press(p, "settings")
    p.locator("[name=mirror]").uncheck()
    p.locator("[name=kg]").fill("60")
    p.locator("#settingsForm [type=submit]").click()
    press(p, "workouts")
    p.locator(".workout-card", has_text="Alpine base").locator('[data-action="selectWorkout"]').click()
    press(p, "demo")
    expect(p.locator("#power")).not_to_have_text("–")
    ratio = p.evaluate("[document.querySelector('#power').textContent / 60, document.querySelector('#wkg').textContent]")
    assert ratio[1] == f"{ratio[0]:.1f} W/kg", ratio
    # Stop the clock, then try the numbers of a usual long ride and the longest there can be.
    p.evaluate("() => { for (let i = setInterval(() => {}, 1e6); i >= 0; i--) clearInterval(i); }")
    note = "Press again to go to the next step. No extra time will be logged."
    p.evaluate("async text => (await import('./ui.mjs')).toast(text, 1e6)", note)
    for numbers in (
        dict(power="215", wkg="3.0 W/kg", target="210", rideTime="1:23:45", totalTime=" / 2:00:00", gear="14"),
        dict(power="1088", wkg="18.1 W/kg", target="250", rideTime="1:48:58", totalTime=" / 2:00:00", gear="-100 W"),
    ):
        p.evaluate("t => { for (const id in t) document.getElementById(id).textContent = t[id]; }", numbers)
        for screen in SCREENS.split():
            width, height = map(int, screen.split("x"))
            p.set_viewport_size({"width": width, "height": height})
            p.wait_for_timeout(60)
            wrong = p.evaluate(PANEL)
            assert not wrong, (screen, numbers["power"], wrong)
    p.close()
    print("PASS the ride panel keeps every control and number on the screen at 20 sizes", flush=True)


# Legs that do whatever ERG asks up to 230 W, stall above it, and come back once the load is off.
LEGS = """() => {
  testBike.cadence = 88;
  testBike.power = 60;
  setInterval(() => {
    const erg = testBike.writes.filter((b) => b[0] === 5).at(-1), asked = erg ? erg[1] + 256 * erg[2] : 60;
    const cadence = testBike.cadence + (asked > 230 ? -2 : asked < 100 ? 2 : 0);
    testBike.cadence = Math.min(88, Math.max(20, cadence));
    testBike.power = testBike.cadence > 45 ? asked : 0;
  }, 100);
}"""


def fast_forward(browser, url):
    """A rider screen of its own whose clock the test moves, so that a long ride takes seconds."""
    context = browser.new_context(viewport={"width": 1250, "height": 780})
    context.clock.install(time=time.time() - 3600)
    p = context.new_page()
    p.set_default_timeout(9200)
    errors = []
    p.on("pageerror", lambda exc: errors.append(str(exc)))
    p.add_init_script(path=str(ROOT / "tests/fake-bluetooth.js"))
    p.add_init_script(
        "localStorage['sihl-settings'] ??= JSON.stringify({quality:'map',sounds:false,ftp:213,kg:71,mirror:false})"
    )
    p.goto(url)
    return context, p, errors


def new_ride(store, before):
    """The one ride saved since. The list goes by when a ride started, and these screens run an hour behind."""
    [ride] = [h for h in store.agenda()["history"] if h not in before]
    return ride


def test_way_back(browser, url, store):
    """A free ride over the end of a one-way course and back down to its start, without pedalling on the descent."""
    before = store.agenda()["history"]
    context, p, errors = fast_forward(browser, url)
    press(p, "workouts")
    p.locator('[data-action=selectWorkout][data-id="open"]').click()
    p.locator('[data-action=route][data-id="buchenegg"]').click()
    expect(p.locator(".route-panel")).to_contain_text("At the end you turn round and ride back.")
    p.evaluate("testBike.zwift = 'absent'")
    press(p, "beginPair")
    expect(p.locator("#ride")).to_be_visible()
    pedal(p, 420, 90)

    def ride_until(text, minutes):
        for _ in range(minutes * 12):
            if p.locator("#lap").inner_text() == text:
                return
            context.clock.run_for(5000)
        raise AssertionError(p.locator("#ride").inner_text())

    def slopes():
        return [int.from_bytes(bytes(b[3:5]), "little", signed=True) for b in p.evaluate("testBike.writes") if b[0] == 17]

    context.clock.run_for(5000)
    expect(p.locator("#lap")).to_have_text("Lap 1")
    expect(p.locator("#climbLabel")).to_have_text("To the top")
    ride_until("Way back", 12)
    expect(p.locator("#toast")).to_have_text("End of the course. You turn round and ride back.")
    p.evaluate("testBike.writes = []")
    context.clock.run_for(20000)
    expect(p.locator("#climbLabel")).to_have_text("Road ahead")
    expect(p.locator("#grade")).to_contain_text("-")
    expect(p.locator("#lapRemaining")).to_contain_text("3.")
    # Rolling down is riding: no pause, although the legs rest all the way.
    pedal(p, 0, 0)
    context.clock.run_for(90000)
    expect(p.locator("#hold")).to_be_hidden()
    assert float(p.locator("#speed").inner_text()) > 35
    assert min(slopes()) < -100 and min(slopes()) >= -500, slopes()
    p.evaluate("testBike.writes = []")
    ride_until("Lap 2", 8)
    expect(p.locator("#toast")).to_have_text("Back at the start. The next lap begins.")
    # It goes up again, so the bike slows down and the ride pauses by itself.
    context.clock.run_for(15000)
    expect(p.locator("#hold")).to_contain_text("Auto-paused. Pedal to carry on.")
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#dialogTitle")).to_be_visible()
    saved = new_ride(store, before)
    assert saved["route"] == "buchenegg" and 7690 < saved["distance"] < 7760 and 290 < saved["ascent"] < 296, saved
    assert not errors, errors
    context.close()
    print("PASS a one-way course there and back: turns, slope both ways, no pause while rolling down", flush=True)


def test_ghost(browser, url, store):
    """The ride before, on the same course, comes along: in words, on the map and on the elevation profile."""
    assert any(h["route"] == "buchenegg" and h["distance"] > 3846.1 for h in store.agenda()["history"])
    context, p, errors = fast_forward(browser, url)
    press(p, "workouts")
    p.locator('[data-action=selectWorkout][data-id="open"]').click()
    p.locator('[data-action=route][data-id="buchenegg"]').click()
    p.evaluate("testBike.zwift = 'absent'")
    press(p, "beginPair")
    expect(p.locator("#ride")).to_be_visible()
    # How far the ghost is ahead on the elevation profile, 500 wide, and whether it is on the map.
    where = """() => {
      const x = id => +document.getElementById(id).getAttribute('transform').match(/[\\d.]+/)[0];
      const seen = id => getComputedStyle(document.getElementById(id)).display !== 'none';
      return seen('mapGhost') && seen('profileGhost') ? x('profileGhost') - x('profileMark') : null;
    }"""
    pedal(p, 250, 90)
    context.clock.run_for(60000)
    expect(p.locator("#ghost")).to_have_text(re.compile(r"^\d+ m behind your best ride$"))
    behind = int(p.locator("#ghost").inner_text().split()[0])
    assert behind > 20 and abs(p.evaluate(where) - behind / 3846.1 * 500) < 0.3, (behind, p.evaluate(where))
    pedal(p, 900, 95)
    context.clock.run_for(90000)
    expect(p.locator("#ghost")).to_have_text(re.compile(r"^\d+ m ahead of your best ride$"))
    ahead = int(p.locator("#ghost").inner_text().split()[0])
    assert ahead > 20 and abs(p.evaluate(where) + ahead / 3846.1 * 500) < 0.3, (ahead, p.evaluate(where))
    press(p, "finish")
    press(p, "saveFinish")
    expect(p.locator("#dialogTitle")).to_be_visible()
    assert not errors, errors
    context.close()
    print("PASS the best ride on the course rides along as a ghost", flush=True)


def test_ramp_test(browser, url, store):
    """A whole ramp test in fast-forward: found from Ride settings, ended by tired legs, its FTP put to use."""
    before = store.agenda()["history"]
    context, p, errors = fast_forward(browser, url)
    press(p, "settings")
    p.locator("#settingsForm [data-action=selectWorkout]").click()
    expect(p.locator("h1")).to_have_text("Ramp test")
    expect(p.locator(".settings-bar")).to_contain_text("ERG")
    press(p, "beginPair")
    expect(action(p, "start")).to_be_visible()
    press(p, "start")
    p.evaluate(LEGS)
    expect(p.locator("#stepLabel")).to_have_text("Warm-up")
    # Five minutes of warm-up, then 98 W and 12 or 13 W more each minute: 226 W holds, 239 W does not.
    context.clock.run_for(5.5 * 60000)
    expect(p.locator("#stepLabel")).to_have_text("Step 1")
    expect(p.locator("#target")).to_have_text("98")
    context.clock.run_for(10 * 60000)
    expect(p.locator("#stepLabel")).to_have_text("Step 11")
    expect(p.locator("#cue")).to_have_text("Hold this minute for an FTP of 170 W.")
    press(p, "skip")
    expect(p.locator("#toast")).to_have_text("Press again to end the test and cool down.")
    p.evaluate("testBike.writes = testBike.writes.slice(-1)")
    context.clock.run_for(60000)
    # The load came off by itself, straight to 65 W, and climbed to the cool-down when the legs came back. No pause.
    expect(p.locator("#hold")).to_be_hidden()
    expect(p.locator("#stepLabel")).to_have_text("Cool-down")
    expect(p.locator("#nextStep")).to_have_text("Final step")
    expect(p.locator("#cue")).to_contain_text("Your FTP comes out at 1")
    asked = [b[1] + 256 * b[2] for b in p.evaluate("testBike.writes") if b[0] == 5]
    assert asked[:3] == [226, 239, 65] and max(asked[2:]) < 100, asked
    context.clock.run_for(5 * 60000)
    expect(p.locator("#dialogTitle")).to_have_text("Test complete")
    result = p.locator(".test-result")
    ftp = int(re.search(r"comes out at (\d+) W", result.inner_text())[1])
    assert 169 <= ftp <= 172, ftp
    expect(result).to_contain_text("Viro now uses 213 W.")
    saved = new_ride(store, before)
    assert saved["workoutId"] == "ramp" and abs(saved["elapsed"] - saved["planned"]) < 0.02, saved
    # Taking it over leaves a half-typed note alone, and changes the targets of the library.
    p.locator("#feedbackForm [name=note]").fill("Gave it everything")
    press(p, "useFtp")
    expect(result).to_contain_text("In use now.")
    expect(p.locator("#feedbackForm [name=note]")).to_have_value("Gave it everything")
    press(p, "close")
    press(p, "workouts")
    expect(p.locator(".explain")).to_contain_text(f"Library targets use {ftp} W FTP")
    p.reload()
    press(p, "history")
    p.locator(f"button.ride-row[data-id='{saved['id']}']").click()
    expect(result).to_contain_text("It is what Viro uses already.")
    assert not errors, errors
    context.close()
    print("PASS a ramp test in fast-forward: tired legs end it, the load comes off, its FTP is put to use", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        test_all(playwright, Path(tmp))
