#!/usr/bin/env python3
"""Builds the upright short (1080x1920, 20 s) for X and YouTube Shorts as a HyperFrames project in short/.
The story: "I was sure it would bomb" -> the numbers -> "so I kept building" -> the Atlantic Coast, looking out to sea -> the link.
Footage: node record_short.mjs (upright clips of the coast, into raw/v-*.webm), converted to short/assets/*.mp4.
Music: the first 20 s of the trailer's score. The ride's own sea, wind and thunder sit under it.
From video/:  python3 build_short.py && cd short && npm run check && npm run render
The numbers are typed in below: check them on the day (YouTube views and comments, GitHub stars and forks)."""
import subprocess, re
VIEWS_K, COMMENTS, STARS, FORKS = 140, 311, 42, 30
# (start in the short, clip, where in the clip to start). Each shot runs until the next begins.
CUTS = [(0, 'open', 0.4), (3.7, 'storm', 0.75), (8.7, 'look', 0.9), (15.9, 'open', 4.5)]
END = 20.0
XF, GAME = 0.4, 2.0
def mean_db(src, start, dur):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-ss', str(start), '-t', str(dur), '-i', src, '-vn', '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True).stderr
    return float(re.search(r'mean_volume: (-?[0-9.]+)', out).group(1))
def mix_ride():                                    # one smooth track of the ride's own sound, as in build_trailer.py
    ins, parts = [], []
    for i, (t0, clip, m0) in enumerate(CUTS):
        t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else END
        a, d = max(0, t0 - XF / 2), (t1 - t0) + XF
        ma = max(0, m0 - (t0 - a))
        gain = min(24, -30 - mean_db(f'short/assets/{clip}.mp4', ma, d)) + (4 if clip == 'storm' else 0)
        ins += ['-ss', str(ma), '-t', str(d), '-i', f'short/assets/{clip}.mp4']
        last = i + 1 == len(CUTS)
        parts.append(f'[{i}:a]volume={gain:.1f}dB,afade=t=in:d={XF if i else 0.01},afade=t=out:st={(d - 1.4) if last else (d - XF):.2f}:d={1.4 if last else XF},adelay={int(a * 1000)}:all=1[r{i}]')
    graph = ';'.join(parts) + ';' + ''.join(f'[r{i}]' for i in range(len(CUTS))) + f'amix=inputs={len(CUTS)}:normalize=0,atrim=0:{END},alimiter=limit=0.9[out]'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *ins, '-filter_complex', graph, '-map', '[out]', '-ar', '48000', 'short/assets/ride.wav'], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-t', str(END), '-i', 'trailer/assets/score.mp3', '-af', f'afade=t=out:st={END - 2.2}:d=2.2', '-ar', '48000', 'short/assets/score.mp3'], check=True)
mix_ride()
FULL = 'position:absolute;left:0;top:0;width:1080px;height:1920px'
NL = '\n'
# The words: (id, start, end, [(class, text), ...]). Lines in one group come in a beat apart.
WORDS = [
    ('w1', 0.3, 3.75, [('sub', 'Two weeks ago I posted a new kind of video.'), ('big', 'I was sure it would bomb.')]),
    ('w3', 9.0, 11.3, [('big', 'So I kept building.')]),
    ('w4', 11.8, 15.6, [('sub', 'New this week'), ('big', 'The Atlantic Coast.'), ('sub', 'Turn your head. Look out to sea.')]),
    ('w5', 16.2, 20.0, [('sub', 'Built with Claude, Spacefast and three.js.'), ('big', 'Have a go.'), ('url', 'golden-hour-ride.space.fast')]),
]
STEP = {'w1': 0.9, 'w4': 0.7, 'w5': 0.8}
vids = []
for i, (t0, clip, m0) in enumerate(CUTS):
    t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else END
    vids.append(f'      <video id="v{i}-{clip}" class="clip" src="assets/{clip}.mp4" muted playsinline data-start="{t0}" data-duration="{round(t1 - t0, 2)}" data-media-start="{m0}" data-track-index="0" style="{FULL};object-fit:cover;z-index:1"></video>')
els, tl = [], []
for gid, a, b, lines in WORDS:
    inner = ''.join(f'<div class="{cls}"><span id="{gid}-{k}">{txt}</span></div>' for k, (cls, txt) in enumerate(lines))
    els.append(f'      <div id="{gid}" class="clip words" data-start="{a}" data-duration="{round(b - a, 2)}" data-track-index="2">{inner}</div>')
    for k in range(len(lines)):
        tl.append(f'tl.fromTo("#{gid}-{k}", {{ opacity: 0, y: 18 }}, {{ opacity: 1, y: 0, duration: 0.6, ease: "power2.out" }}, {round(a + k * STEP.get(gid, 0.7), 2)});')
        if b < END: tl.append(f'tl.to("#{gid}-{k}", {{ opacity: 0, duration: 0.35, ease: "power1.in" }}, {round(b - 0.4, 2)});')
# the numbers: three rows over the storm, each counting up as it arrives
NA, NB = 3.9, 8.6
rows = [('n0', 'views', VIEWS_K, 'k'), ('n1', 'comments', COMMENTS, ''), ('n2', 'GitHub stars', STARS, ''), ('n3', 'forks', FORKS, '')]
cell = lambda r: f'<div class="num" id="{r[0]}"><b id="{r[0]}-v">0{r[3]}</b><i>{r[1]}</i></div>'
els.append(f'      <div id="nums" class="clip words" data-start="{NA}" data-duration="{round(NB - NA, 2)}" data-track-index="3">{cell(rows[0])}{cell(rows[1])}<div class="pair">{cell(rows[2])}{cell(rows[3])}</div></div>')
for k, (nid, _, val, suf) in enumerate(rows):
    at = round(NA + 0.15 + min(k, 2) * 0.85 + (0.25 if k == 3 else 0), 2)
    tl.append(f'tl.fromTo("#{nid}", {{ opacity: 0, y: 24 }}, {{ opacity: 1, y: 0, duration: 0.5, ease: "power2.out" }}, {at});')
    tl.append(f'(() => {{ const o = {{ v: 0 }}, el = document.getElementById("{nid}-v"); tl.to(o, {{ v: {val}, duration: 1.1, ease: "power2.out", onUpdate: () => {{ el.textContent = Math.round(o.v) + "{suf}"; }} }}, {at}); }})();')
    tl.append(f'tl.to("#{nid}", {{ opacity: 0, duration: 0.35, ease: "power1.in" }}, {round(NB - 0.4, 2)});')
els.append(f'      <div id="black" class="clip" data-start="{END - 0.9}" data-duration="0.9" data-track-index="4"><div id="black-in"></div></div>')
tl.append(f'tl.fromTo("#black-in", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.85, ease: "power1.in" }}, {round(END - 0.9, 2)});')

open('short/index.html', 'w').write(f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1080, height=1920" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: 1080px; height: 1920px; overflow: hidden; background: #000; color: #f4ede1; font-family: Inter, sans-serif; }}
      /* a soft dark band behind the words, so they sit on the picture without a box */
      #shade {{ {FULL}; z-index: 2; background: linear-gradient(180deg, rgba(14,10,8,0) 30%, rgba(14,10,8,.55) 52%, rgba(14,10,8,.6) 75%, rgba(14,10,8,.35) 100%); }}
      .words {{ position: absolute; left: 96px; top: 900px; width: 860px; z-index: 3; text-shadow: 0 2px 26px rgba(0,0,0,.6); }}
      .words span {{ display: inline-block; }}
      .big {{ font-family: 'EB Garamond', serif; font-size: 124px; line-height: 1.02; letter-spacing: -.01em; margin: 14px 0 18px; }}
      .sub {{ font-family: 'EB Garamond', serif; font-style: italic; font-size: 54px; line-height: 1.22; color: #efe4d2; }}
      .url {{ font-family: 'EB Garamond', serif; font-style: italic; font-size: 58px; margin-top: 10px; color: #ffd39a; }}
      #nums {{ top: 760px; }}
      .num {{ margin-bottom: 26px; }}
      .num b {{ display: block; font-family: 'EB Garamond', serif; font-weight: 400; font-size: 210px; line-height: .95; letter-spacing: -.02em; font-variant-numeric: tabular-nums lining-nums; }}
      .num i {{ display: block; font-family: Inter, sans-serif; font-style: normal; font-size: 30px; letter-spacing: .2em; text-transform: uppercase; color: #ffd39a; margin-top: 2px; }}
      .pair {{ display: flex; gap: 90px; }}
      .pair .num b {{ font-size: 150px; }}
      #black {{ {FULL}; z-index: 5; }} #black-in {{ {FULL}; background: #000; }}
    </style>
  </head>
  <body>
    <!-- Golden Hour Ride short. Generated by ../build_short.py: edit that, not this. -->
    <div id="root" data-composition-id="main" data-start="0" data-duration="{END}" data-width="1080" data-height="1920">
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
print('short', END, 's')
