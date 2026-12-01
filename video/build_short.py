#!/usr/bin/env python3
"""Builds the upright short (1080x1920, 25 s) for X and YouTube Shorts as a HyperFrames project in short/.
Scenery from the ride and nothing else, with a few quiet words naming what is new: the Atlantic Coast, looking around,
the Four Seasons. (The story and the numbers are in the post that goes with it, not in the film.)
Footage: node record_short.mjs (upright clips, into raw/v-*.webm), converted to short/assets/*.mp4.
Music: the first 25 s of the trailer's score (the bells come in just after). The ride's own sea, wind and thunder sit under it.
From video/:  python3 build_short.py && cd short && npm run check && npm run render"""
import subprocess, re
# (start in the short, clip, where in the clip to start). Each shot runs until the next begins.
# The three seasons start at the same place in the lane, so the cuts between them read as the year turning.
CUTS = [(0, 'open', 0.4), (5.0, 'look', 1.0), (11.8, 'storm', 0.5), (14.8, 'autumn', 1.5), (17.1, 'winter', 1.5), (19.4, 'spring', 1.5), (21.7, 'open', 4.8)]
END = 25.0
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
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-t', str(END), '-i', 'trailer/assets/score.mp3', '-af', f'afade=t=out:st={END - 2.6}:d=2.6', '-ar', '48000', 'short/assets/score.mp3'], check=True)
mix_ride()
FULL = 'position:absolute;left:0;top:0;width:1080px;height:1920px'
NL = '\n'
# The words, small and low: (id, start, end, label, line).
WORDS = [
    ('w1', 1.0, 4.7, 'New route', 'The Atlantic Coast'),
    ('w2', 7.2, 11.4, 'New', 'Look around as you ride'),
    ('w3', 15.1, 21.4, 'New route', 'The Four Seasons'),
    ('w4', 22.1, 25.0, 'Free, in your browser', 'golden-hour-ride.space.fast'),
]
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
      /* a little shadow low down, so the small words sit on the picture without a box */
      #shade {{ {FULL}; z-index: 2; background: linear-gradient(180deg, rgba(14,10,8,0) 52%, rgba(14,10,8,.42) 72%, rgba(14,10,8,.3) 100%); }}
      .words {{ position: absolute; left: 92px; top: 1290px; width: 820px; z-index: 3; text-shadow: 0 2px 22px rgba(0,0,0,.7); }}
      .words i {{ display: block; font-family: Inter, sans-serif; font-style: normal; font-weight: 500; font-size: 28px; letter-spacing: .22em; text-transform: uppercase; color: #ffd39a; }}
      .words b {{ display: block; font-family: 'EB Garamond', serif; font-weight: 400; font-style: italic; font-size: 68px; line-height: 1.12; margin-top: 12px; color: #f4ede1; }}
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
