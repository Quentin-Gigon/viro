#!/usr/bin/env python3
"""Builds the short for X and YouTube, twice, as HyperFrames projects: upright (1080x1920) in short/ and landscape
(1920x1080) in short-wide/. 36 s each, the same cut.
Scenery from the ride and nothing else, with a few quiet words naming what is new: the Atlantic Coast, looking around,
and Christmas to finish. (The story and the numbers are in the post that goes with it, not in the film.)
Footage: node record_short.mjs (upright, raw/v-*.webm) and WIDE=1 node record_short.mjs (landscape, raw/w-*.webm),
converted to short/assets/*.mp4 and short-wide/assets/*.mp4.
Music: the trailer's score. The picture is cut to it: the bells come in (25.4 s) over the lit Christmas trees, and the film
ends with the music. The ride's own sea, wind, thunder and sleigh bells sit under it.
From video/:  python3 build_short.py, then in each of short/ and short-wide/:  npm run check && npm run render"""
import subprocess, re
# (start in the short, clip, where in the clip to start). Each shot runs until the next begins.
# The coast: the head turns out to sea at 5.6 s, holds, and is back on the road by 14.4 s; lightning at 15.8 s.
# Christmas: a slow look right at the lit trees (the bells come in at 25.4 s, on the hold), then Father Christmas crossing the sky.
CUTS = [(0, 'open', 0.4), (5.0, 'look', 1.2), (15.4, 'storm', 0.7), (19.0, 'xlook', 0.4), (28.4, 'santa', 0.2)]
END = 36.0
XF, GAME = 0.4, 2.0
LIFT = {'storm': 4, 'santa': 5}       # dB above the common level: the thunder and Father Christmas's bells should carry
# The words, small and low: (id, start, end, label, line).
WORDS = [
    ('w1', 0.9, 4.5, 'New route', 'The Atlantic Coast'),
    ('w2', 8.6, 12.6, 'New', 'Look around as you ride'),
    ('w4', 21.6, 26.2, 'And for December', 'The Alps at Christmas'),
    ('w5', 29.3, 32.2, 'Look up', 'Father Christmas'),
    ('w6', 32.6, 36.0, 'Free, in your browser', 'golden-hour-ride.space.fast'),
]
NL = '\n'
def mean_db(src, start, dur):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-ss', str(start), '-t', str(dur), '-i', src, '-vn', '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True).stderr
    m = re.search(r'mean_volume: (-?[0-9.]+)', out)
    return float(m.group(1)) if m else -60.0        # a stretch with no sound at all reports no level
def mix_ride(d0):                                  # one smooth track of the ride's own sound, as in build_trailer.py
    ins, parts = [], []
    for i, (t0, clip, m0) in enumerate(CUTS):
        t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else END
        a, d = max(0, t0 - XF / 2), (t1 - t0) + XF
        ma, d = round(max(0, m0 - (t0 - a)), 3), round(d, 3)
        gain = min(18, -30 - mean_db(f'{d0}/assets/{clip}.mp4', ma, d) + LIFT.get(clip, 0))      # a near-silent shot is not turned up into hiss
        ins += ['-ss', str(ma), '-t', str(d), '-i', f'{d0}/assets/{clip}.mp4']
        last = i + 1 == len(CUTS)
        parts.append(f'[{i}:a]volume={gain:.1f}dB,afade=t=in:d={XF if i else 0.01},afade=t=out:st={(d - 1.8) if last else (d - XF):.2f}:d={1.8 if last else XF},adelay={int(a * 1000)}:all=1[r{i}]')
    graph = ';'.join(parts) + ';' + ''.join(f'[r{i}]' for i in range(len(CUTS))) + f'amix=inputs={len(CUTS)}:normalize=0,atrim=0:{END},alimiter=limit=0.9[out]'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *ins, '-filter_complex', graph, '-map', '[out]', '-ar', '48000', f'{d0}/assets/ride.wav'], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-t', str(END), '-i', 'trailer/assets/score.mp3', '-af', f'afade=t=out:st={END - 2.4}:d=2.4', '-ar', '48000', f'{d0}/assets/score.mp3'], check=True)

def build(d0, W, H, words_css, label_px, line_px, shade, big=()):
    mix_ride(d0)
    FULL = f'position:absolute;left:0;top:0;width:{W}px;height:{H}px'
    vids = []
    for i, (t0, clip, m0) in enumerate(CUTS):
        t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else END
        vids.append(f'      <video id="v{i}-{clip}" class="clip" src="assets/{clip}.mp4" muted playsinline data-start="{t0}" data-duration="{round(t1 - t0, 2)}" data-media-start="{m0}" data-track-index="0" style="{FULL};object-fit:cover;z-index:1"></video>')
    els, tl = [], []
    for gid, a, b, label, line in WORDS:
        els.append(f'      <div id="{gid}" class="clip words" data-start="{a}" data-duration="{round(b - a, 2)}" data-track-index="2"><i id="{gid}-0">{label}</i><b id="{gid}-1">{line}</b></div>')
        for k in range(2):
            tl.append(f'tl.fromTo("#{gid}-{k}", {{ opacity: 0, y: 12 }}, {{ opacity: 1, y: 0, duration: 0.8, ease: "power2.out" }}, {round(a + k * 0.35, 2)});')
            if b < END: tl.append(f'tl.to("#{gid}-{k}", {{ opacity: 0, duration: 0.5, ease: "power1.in" }}, {round(b - 0.55, 2)});')
    for gid, a, b, rows in big:                    # the YouTube cut's big words: (id, start, end, [(class, text), ...])
        inner = ''.join(f'<span id="{gid}-{k}" class="{c}">{t}</span>' for k, (c, t) in enumerate(rows))
        els.append(f'      <div id="{gid}" class="clip big" data-start="{a}" data-duration="{round(b - a, 2)}" data-track-index="3">{inner}</div>')
        for k in range(len(rows)):
            if a == 0: tl.append(f'tl.fromTo("#{gid}-{k}", {{ scale: 1.07 }}, {{ scale: 1, duration: 2.6, ease: "power2.out" }}, 0);')      # there on the very first frame
            else: tl.append(f'tl.fromTo("#{gid}-{k}", {{ opacity: 0, y: 26 }}, {{ opacity: 1, y: 0, duration: 0.55, ease: "power3.out" }}, {round(a + 0.1 + k * 0.42, 2)});')
            tl.append(f'tl.to("#{gid}-{k}", {{ opacity: 0, duration: 0.35, ease: "power1.in" }}, {round(b - 0.4, 2)});')
    els.append(f'      <div id="black" class="clip" data-start="{END - 1.0}" data-duration="1.0" data-track-index="4"><div id="black-in"></div></div>')
    tl.append(f'tl.fromTo("#black-in", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.95, ease: "power1.in" }}, {round(END - 1.0, 2)});')
    open(f'{d0}/index.html', 'w').write(f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={W}, height={H}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {W}px; height: {H}px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: {W}px; height: {H}px; overflow: hidden; background: #000; color: #f4ede1; font-family: Inter, sans-serif; }}
      /* a little shadow behind the small words, so they sit on the picture without a box */
      #shade {{ {FULL}; z-index: 2; background: {shade}; }}
      .words {{ position: absolute; {words_css} z-index: 3; text-shadow: 0 2px 22px rgba(0,0,0,.7); }}
      .words i {{ display: block; font-family: Inter, sans-serif; font-style: normal; font-weight: 500; font-size: {label_px}px; letter-spacing: .22em; text-transform: uppercase; color: #ffd39a; }}
      .words b {{ display: block; font-family: 'EB Garamond', serif; font-weight: 400; font-style: italic; font-size: {line_px}px; line-height: 1.12; margin-top: 12px; color: #f4ede1; }}
      .big {{ position: absolute; left: 80px; top: 470px; width: 920px; z-index: 3; text-shadow: 0 3px 30px rgba(0,0,0,.8), 0 0 90px rgba(0,0,0,.55); }}
      .big span {{ display: block; transform-origin: 0 50%; }}
      .big .num {{ font-weight: 800; font-size: 232px; line-height: .95; letter-spacing: -.035em; color: #ffd39a; }}
      .big .say {{ font-weight: 700; font-size: 88px; line-height: 1.06; letter-spacing: -.02em; margin-top: 18px; }}
      .big .say em {{ font-style: normal; color: #ffd39a; }}
      .big .sub {{ font-weight: 500; font-size: 56px; line-height: 1.2; margin-top: 40px; }}
      .big .row {{ font-weight: 700; font-size: 84px; line-height: 1.05; letter-spacing: -.02em; margin-bottom: 34px; }}
      .big .row em {{ font-style: normal; font-weight: 800; color: #ffd39a; }}
      .big .lab {{ font-weight: 600; font-size: 34px; letter-spacing: .22em; text-transform: uppercase; color: #ffd39a; }}
      .big .ser {{ font-family: 'EB Garamond', serif; font-style: italic; font-weight: 400; font-size: 124px; line-height: 1.02; margin-top: 20px; }}
      #black {{ {FULL}; z-index: 5; }} #black-in {{ {FULL}; background: #000; }}
    </style>
  </head>
  <body>
    <!-- Golden Hour Ride short. Generated by ../build_short.py: edit that, not this. -->
    <div id="root" data-composition-id="main" data-start="0" data-duration="{END}" data-width="{W}" data-height="{H}">
{NL.join(vids)}
      <audio id="ride" class="clip" src="assets/ride.wav" data-start="0" data-duration="{END}" data-track-index="5" data-volume="{GAME}"></audio>
      <audio id="music" class="clip" src="assets/score.mp3" data-start="0" data-duration="{END}" data-track-index="6" data-volume="1.4"></audio>
      <div id="shade" class="clip" data-start="0" data-duration="{END}" data-track-index="1"></div>
{NL.join(els)}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      (() => {{
      const tl = gsap.timeline({{ paused: true }});
      {(NL + '      ').join(tl)}
      tl.to({{}}, {{ duration: 0.01 }}, {round(END - 0.02, 2)});
      window.__timelines["main"] = tl;
      }})();
    </script>
  </body>
</html>
""")
    print(d0, f'{W}x{H}', END, 's')

build('short', 1080, 1920, 'left: 92px; top: 1290px; width: 820px;', 28, 68, 'linear-gradient(180deg, rgba(14,10,8,0) 52%, rgba(14,10,8,.42) 72%, rgba(14,10,8,.3) 100%)')
build('short-wide', 1920, 1080, 'left: 150px; top: 800px; width: 1300px;', 30, 76, 'linear-gradient(90deg, rgba(14,10,8,.4), rgba(14,10,8,0) 50%), linear-gradient(0deg, rgba(14,10,8,.5), rgba(14,10,8,0) 36%)')

# The YouTube cut (upright): the same film, but it opens on the lightning with the numbers from the first video, then
# "since then". Same length and the same Christmas half, so the bells still land on the lit trees.
CUTS = [(0, 'open', 0.4), (3.8, 'storm', 1.4), (7.6, 'look', 0.6), (19.0, 'xlook', 0.4), (28.4, 'santa', 0.2)]
WORDS = [w for w in WORDS if w[0] in ('w4', 'w5', 'w6')] + [('w2', 15.9, 18.7, 'New', 'Look around as you ride')]
BIG = [
    ('h0', 0, 3.7, [('num', '140,000'), ('say', 'people watched my video about an indoor cycling app I built')]),
    ('h1', 3.9, 7.5, [('say', 'I was pretty worried it would <em>bomb.</em>'), ('sub', 'It&rsquo;s nothing like what my channel normally does.')]),
    ('h2', 7.7, 11.8, [('row', '<em>311</em> comments'), ('row', '<em>43</em> stars on GitHub'), ('row', '<em>30</em> forks'), ('row', 'fixes from <em>3</em> strangers')]),
    ('h3', 12.0, 15.7, [('lab', 'Since then: big updates'), ('ser', 'Two beautiful<br>new rides')]),
]
build('short-yt', 1080, 1920, 'left: 92px; top: 1290px; width: 820px;', 28, 68, 'linear-gradient(180deg, rgba(14,10,8,.28) 0%, rgba(14,10,8,.2) 52%, rgba(14,10,8,.42) 72%, rgba(14,10,8,.3) 100%)', BIG)
