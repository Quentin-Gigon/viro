"""The rider's own AI in a real browser, against the pretend provider of test_ai.py.

Run like browser_smoke.py. Uses no key, no account and no internet. VIRO_SHOTS=folder keeps pictures.
"""

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "bridge"), str(ROOT / "tests")]

ANSWER = {
    "title": "Tired legs, short hills",
    "note": "Yesterday was long, so most of this is easy.",
    "steps": [
        {"label": "Warm-up", "minutes": 10, "from": 40, "to": 65, "cue": "Spin easily."},
        {"label": "Hill <b>1</b>", "minutes": 3, "from": 95, "to": 95, "cue": ""},
        {"label": "Easy", "minutes": 20, "from": 55, "to": 55, "cue": ""},
        {"label": "Cool-down", "minutes": 7, "from": 55, "to": 35, "cue": ""},
    ],
}


def run(playwright, folder):
    os.environ["SIHL_HOME"] = str(folder)
    import ai
    import server
    import store
    from test_ai import KEY, Provider, stream

    assert store.ROOT == folder, "Never run against real storage"
    provider, opened = Provider(), []
    delta = {"type": "response.output_text.delta", "delta": json.dumps(ANSWER)}
    provider.answers["/responses"] = (200, stream(delta, {"type": "response.completed"}))
    app = server.make_server(0)
    app.ai = ai.OwnAI(send=provider, browser=opened.append)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    browser = playwright.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM_BIN") or None)
    p = browser.new_context(viewport={"width": 1250, "height": 900}).new_page()
    p.set_default_timeout(9200)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))

    def press(act, **more):
        p.locator(f'button[data-action="{act}"]:visible', **more).last.click()

    def shot(name):
        if os.getenv("VIRO_SHOTS"):
            p.wait_for_timeout(300)
            p.screenshot(path=f"{os.environ['VIRO_SHOTS']}/{name}.png")

    p.goto(f"http://127.0.0.1:{app.server_port}/")
    card, sheet = p.locator(".ai-card"), p.locator("#sheet")
    expect(card).to_contain_text("Add your AI coach")
    card.scroll_into_view_if_needed()
    shot("1-home")
    press("ai")
    shot("2-choose")
    press("aiConnect", has_text="Claude")
    expect(sheet.locator("a").first).to_have_attribute("href", "https://platform.claude.com/settings/keys")
    shot("3-claude")
    # A key that is refused stays in the box, with the reason.
    provider.answers["/models"] = (401, "{}")
    sheet.locator("[name=key]").fill(KEY)
    sheet.locator("[type=submit]").click()
    expect(p.locator("#toast")).to_contain_text("did not accept the API key")
    del provider.answers["/models"]
    press("aiChoose")
    press("aiConnect", has_text="ChatGPT")
    shot("4-chatgpt")
    press("aiSignIn")
    expect(sheet).to_contain_text("browser window that has opened")
    sent = {k: v[0] for k, v in parse_qs(urlsplit(opened[-1]).query).items()}
    provider.nonce = sent["nonce"]
    urlopen(f"{sent['redirect_uri']}?code=c&client_id=oaiapp_1&state={sent['state']}", timeout=5).close()
    expect(sheet).to_contain_text("Using ChatGPT plan")
    print("PASS Choosing an AI, a refused key, signing in with ChatGPT", flush=True)
    sheet.locator("[name=wish]").fill("40 minutes, tired legs")
    shot("5-ask")
    sheet.locator("[type=submit]").click()
    expect(sheet).to_contain_text("Tired legs, short hills")
    expect(sheet.locator(".steps li")).to_have_count(4)
    assert sheet.locator(".steps b b").count() == 0, "the AI's text became markup"
    shot("6-answer")
    told = json.loads(next(b for u, b, _ in reversed(provider.asked) if u.endswith("/responses"))["input"][0]["content"])
    assert told["riderAsks"] == "40 minutes, tired legs", told
    # A change builds on the suggestion.
    sheet.locator("[name=wish]").fill("shorter")
    sheet.locator("[type=submit]").click()
    expect(sheet.locator("[name=wish]")).to_have_value("")
    told = json.loads(provider.asked[-1][1]["input"][0]["content"])
    assert told["yourLastSuggestion"]["title"] == ANSWER["title"], told
    # An error keeps what was typed and the suggestion.
    provider.answers["/responses"] = (429, '{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}')
    sheet.locator("[name=wish]").fill("longer")
    sheet.locator("[type=submit]").click()
    expect(sheet.get_by_text("Manage usage")).to_have_attribute("href", "https://chatgpt.com/settings/usage")
    expect(sheet.locator("[name=wish]")).to_have_value("longer")
    press("aiRide")
    expect(p.locator(".hero h1")).to_have_text("Tired legs, short hills")
    expect(p.locator(".hero .origin")).to_contain_text("Your AI coach")
    press("workouts")
    expect(p.locator(".workout-card").first).to_contain_text("Tired legs, short hills")
    print("PASS Asking, changing, a used-up plan, and riding the workout", flush=True)
    press("ai")
    press("aiForget")
    expect(sheet).to_contain_text("Add your AI coach")
    press("close")
    press("home")
    expect(card).to_contain_text("Connect ChatGPT or Claude")
    p.set_viewport_size({"width": 390, "height": 844})
    card.scroll_into_view_if_needed()
    shot("7-phone")
    assert not p.evaluate("document.documentElement.scrollWidth > innerWidth"), "the phone page scrolls sideways"
    assert "access-" not in p.evaluate("JSON.stringify(localStorage)")
    # A server without an AI connection shows no button.
    p.route("**/api/ai", lambda r: r.fulfill(status=404, json={"error": "Not found"}))
    p.reload()
    expect(p.locator(".route-card").first).to_be_visible()
    time.sleep(0.5)
    expect(card).to_have_count(0)
    assert not errors, errors
    print("PASS Disconnecting, a phone-sized screen, and a server without this", flush=True)
    browser.close()
    app.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home, sync_playwright() as playwright:
        run(playwright, Path(home).resolve())
