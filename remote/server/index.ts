import { capsule, endpoint, json, redirect, string, table } from "@spacefast/zero/server";

// The phone remote's relay. A phone posts a tap under the pairing code shown on the laptop;
// the laptop asks for taps newer than the last one it saw. Taps are deleted once they are a minute old.
// It also carries what the ride is doing back to the phone, and, when asked, the ride file.
const CODE = /^[a-z0-9]{6,12}$/, ACTION = /^(gear[+-]|weather(:[a-z]{3,12})?|pacer([+-]|:(on|off|wait|strict))?|sound:(world|music):(on|off)|vol:(world|music)[+-]|glance:(left|right)|look:(off|-?[0-9]{1,3}:-?[0-9]{1,2})|stop|resume|newride|restart|file|hello)$/;

// where Strava sends the rider back to: the sign-in page at the address the ride was opened at, which the ride tells us.
// (Strava itself only ever sends people to the one domain the app is registered with, so a made-up address gets nowhere.)
const stravaBack = (ctx: any, host: string) =>
  "https://" + (/^[a-z0-9.-]{4,100}$/.test(host) ? host : (ctx.env.SPACEFAST_SPACE_SLUG || "golden-hour-ride") + ".space.fast") + "/strava.html";

export default capsule({
  name: "golden-hour-ride",
  schema: {
    taps: table({ code: string(), action: string(), at: string() }).index("by_code", ["code"]),
    files: table({ code: string(), part: string(), name: string(), data: string(), at: string() }).index("by_code", ["code"]),
    states: table({ code: string(), data: string(), at: string() }).index("by_code", ["code"]),
  },
  endpoints: {
    tap: endpoint({ mode: "write", method: "POST", path: "/api/remote/tap" }, async (ctx, req) => {
      const body = (await req.json()) as { code?: string; action?: string };
      if (!body || !CODE.test(body.code ?? "") || !ACTION.test(body.action ?? "")) return json({ ok: false });
      const now = Date.now();
      if (Math.random() < 0.1) {                          // tidy taps over a minute old about one tap in ten, to keep each tap quick
        const old = await ctx.db.taps.withIndex("by_code", (r) => r.eq("code", body.code!)).collect();
        for (const row of old) if (now - Number(row.at) > 60000) await ctx.db.taps.delete(row.id);
      }
      await ctx.db.taps.insert({ code: body.code!, action: body.action!, at: String(now) });
      return json({ ok: true, at: now });
    }),
    // the laptop posts what the ride is doing (gear, weather, pacer), so the phone can show it
    setState: endpoint({ mode: "write", method: "POST", path: "/api/remote/state" }, async (ctx, req) => {
      const body = (await req.json()) as { code?: string; state?: unknown };
      const data = JSON.stringify(body?.state ?? {});
      if (!body || !CODE.test(body.code ?? "") || data.length > 1600) return json({ ok: false });
      const old = await ctx.db.states.withIndex("by_code", (r) => r.eq("code", body.code!)).collect();
      for (const row of old) await ctx.db.states.delete(row.id);
      await ctx.db.states.insert({ code: body.code!, data, at: String(Date.now()) });
      return json({ ok: true });
    }),
    getState: endpoint({ mode: "read", method: "GET", path: "/api/remote/state" }, async (ctx, req) => {
      const q = req.query as any, code = String((q && typeof q.get === "function" ? q.get("code") : q?.code) ?? "");
      if (!CODE.test(code)) return json({ state: null });
      const row = await ctx.db.states.withIndex("by_code", (r) => r.eq("code", code)).first();
      return json({ state: row ? JSON.parse(row.data) : null, at: row ? Number(row.at) : 0 });
    }),
    // The ride file, on its way from the laptop to the phone: gzipped, base64, in parts of up to 60,000 characters (the runtime refuses a bigger row).
    // Part 0 clears whatever was there before. The phone clears it again once it has the file.
    putFile: endpoint({ mode: "write", method: "POST", path: "/api/remote/file" }, async (ctx, req) => {
      const body = (await req.json()) as { code?: string; part?: number; of?: number; name?: string; data?: string; clear?: boolean };
      if (!body || !CODE.test(body.code ?? "")) return json({ ok: false });
      const old = await ctx.db.files.withIndex("by_code", (r) => r.eq("code", body.code!)).collect();
      if (body.clear || body.part === 0) for (const row of old) await ctx.db.files.delete(row.id);
      if (body.clear) return json({ ok: true });
      const part = Number(body.part), of = Number(body.of), data = String(body.data ?? ""), name = String(body.name ?? "");
      if (!(part >= 0 && part < of && of <= 40) || data.length > 60000 || !/^[A-Za-z0-9+/=]+$/.test(data) || !/^[a-z0-9-]{1,60}\.tcx$/.test(name)) return json({ ok: false });
      await ctx.db.files.insert({ code: body.code!, part: part + "/" + of, name, data, at: String(Date.now()) });
      return json({ ok: true });
    }),
    getFile: endpoint({ mode: "read", method: "GET", path: "/api/remote/file" }, async (ctx, req) => {
      const q = req.query as any, code = String((q && typeof q.get === "function" ? q.get("code") : q?.code) ?? "");
      if (!CODE.test(code)) return json({ file: null });
      const rows = await ctx.db.files.withIndex("by_code", (r) => r.eq("code", code)).collect();
      if (!rows.length) return json({ file: null });
      const of = Number(rows[0].part.split("/")[1]);
      if (rows.length < of) return json({ file: null });           // still arriving
      rows.sort((a, b) => parseInt(a.part) - parseInt(b.part));
      return json({ file: { name: rows[0].name, data: rows.map((r) => r.data).join(""), at: Number(rows[rows.length - 1].at) } });
    }),
    // Strava. The rider's browser sends the ride to Strava itself; these three only do what needs the app's secret key:
    // say whether Strava is set up, send the rider to Strava's sign-in, and swap the sign-in code (or an old key) for a fresh key.
    // Nothing about the rider is kept here: the keys go back to their browser and stay there.
    stravaConfig: endpoint({ mode: "read", method: "GET", path: "/api/strava/config" }, (ctx) =>
      json({ ready: Boolean(ctx.env.STRAVA_CLIENT_ID && ctx.env.STRAVA_CLIENT_SECRET) }),
    ),
    stravaStart: endpoint({ mode: "read", method: "GET", path: "/api/strava/start" }, (ctx, req) => {
      const q = req.query as any, get = (k: string) => String((q && typeof q.get === "function" ? q.get(k) : q?.[k]) ?? ""), state = get("state");
      if (!ctx.env.STRAVA_CLIENT_ID || !/^[a-z0-9]{8,40}$/.test(state)) return redirect("/strava.html?error=not_set_up");
      return redirect("https://www.strava.com/oauth/authorize?client_id=" + encodeURIComponent(ctx.env.STRAVA_CLIENT_ID) + "&response_type=code&approval_prompt=auto&scope=activity%3Awrite"
        + "&redirect_uri=" + encodeURIComponent(stravaBack(ctx, get("host"))) + "&state=" + state);
    }),
    stravaToken: endpoint({ mode: "read", method: "POST", path: "/api/strava/token" }, async (ctx, req) => {
      const body = (await req.json()) as { code?: string; refresh?: string };
      const id = ctx.env.STRAVA_CLIENT_ID, secret = ctx.env.STRAVA_CLIENT_SECRET;
      if (!id || !secret) return json({ ok: false, error: "not_set_up" });
      const code = String(body?.code ?? ""), refresh = String(body?.refresh ?? "");
      if (!/^[A-Za-z0-9_-]{10,200}$/.test(code || refresh)) return json({ ok: false, error: "bad_request" });
      const form = "client_id=" + encodeURIComponent(id) + "&client_secret=" + encodeURIComponent(secret)
        + (code ? "&grant_type=authorization_code&code=" + code : "&grant_type=refresh_token&refresh_token=" + refresh);
      try {
        const r = await fetch("https://www.strava.com/api/v3/oauth/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: form });
        const j = (await r.json()) as any;
        if (!r.ok || !j?.access_token) { ctx.log.warn("strava token refused", { status: r.status }); return json({ ok: false, error: "refused" }); }
        return json({ ok: true, access: j.access_token, refresh: j.refresh_token, until: j.expires_at, name: j.athlete?.firstname ?? "" });
      } catch (e) {
        ctx.log.error("strava token failed", { message: String((e as Error)?.message ?? e) });
        return json({ ok: false, error: "unreachable" });
      }
    }),
    poll: endpoint({ mode: "read", method: "GET", path: "/api/remote/poll" }, async (ctx, req) => {
      // the query arrives as a plain object or as URLSearchParams, depending on the runtime version
      const q = req.query as any, get = (k: string) => (q && typeof q.get === "function" ? q.get(k) : q?.[k]);
      const code = String(get("code") ?? ""), after = Number(get("after") ?? 0);
      if (get("debug")) return json({ query: typeof q, keys: q ? Object.keys(q) : [], url: req.url, code, after });
      if (!CODE.test(code)) return json({ taps: [], now: Date.now() });
      const rows = await ctx.db.taps.withIndex("by_code", (r) => r.eq("code", code)).collect();
      const taps = rows.map((r) => ({ action: r.action, at: Number(r.at) })).filter((t) => t.at > after).sort((a, b) => a.at - b.at);
      return json({ taps, now: Date.now() });
    }),
  },
});
