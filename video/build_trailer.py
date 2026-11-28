#!/usr/bin/env python3
"""Builds the Golden Hour Ride trailer, "One evening", as a HyperFrames project in trailer/.
Real gameplay only, the ride's own sound, no music. The light changes shot by shot through an evening:
low sun, the real Leckhampton hill, mist, rain on the lens, the pacer pulling away, then Christmas snow at dusk
with a sleigh going by, and the sound carrying on, muffled, under the title.
Record first (node record.mjs), then ./convert.sh, then from video/:
    python3 build_trailer.py && cd trailer && npm run check && npm run render"""
# (start in the trailer, clip, where in the clip to start). Each shot runs until the next begins.
CUTS = [(0, 'golden', 1.5), (4.8, 'leck', 5.3), (7.9, 'mist', 6.6), (10.9, 'rain', 3.5), (13.9, 'pacer', 0.3), (17.1, 'xmas', 0.2)]
VOL = {'rain': 0.3, 'pacer': 1.3, 'xmas': 1.9}   # evens the shots out: rain is loud, the snow quiet, and the sleigh should carry
OUT = 23.4            # last picture; the title card fades up over it
END = OUT + 6.4
FULL = 'position:absolute;left:0;top:0;width:1920px;height:1080px'
NL = '\n'

vids = []
for i, (t0, clip, m0) in enumerate(CUTS):
    t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else OUT + 0.7
    vids.append(f'      <video id="v-{clip}" class="clip" src="assets/{clip}.mp4" data-has-audio="true" data-volume="{VOL.get(clip, 1)}" playsinline data-start="{t0}" data-duration="{round(t1 - t0, 2)}" data-media-start="{m0}" data-track-index="0" style="{FULL};object-fit:cover;z-index:1"></video>')

C = OUT                 # card start
tl = [
    # REAL GAMEPLAY, small, top centre, over the opening shot
    'tl.fromTo("#tag-in", { opacity: 0 }, { opacity: 1, duration: 0.6, ease: "power1.out" }, 0.5);',
    'tl.to("#tag-in", { opacity: 0, duration: 0.6, ease: "power1.in" }, 3.9);',
    # the card: up from the last shot, the sun sinking to the horizon, then the words one by one
    f'tl.fromTo("#card-in", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.7, ease: "power1.inOut" }}, {C});',
    f'tl.fromTo("#sun", {{ y: -150 }}, {{ y: 40, duration: 6.2, ease: "sine.out" }}, {C});',
    f'tl.fromTo("#glow", {{ opacity: 0.55 }}, {{ opacity: 1, duration: 6.2, ease: "sine.out" }}, {C});',
    f'tl.fromTo("#t-name-in", {{ opacity: 0, y: 18 }}, {{ opacity: 1, y: 0, duration: 1.1, ease: "power2.out" }}, {C + 0.6});',
    f'tl.fromTo("#t-line-in", {{ opacity: 0, y: 12 }}, {{ opacity: 1, y: 0, duration: 0.9, ease: "power2.out" }}, {C + 1.5});',
    f'tl.fromTo("#t-cap-in", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.9, ease: "power1.out" }}, {C + 2.2});',
    f'tl.fromTo("#t-url-in", {{ opacity: 0, y: 10 }}, {{ opacity: 1, y: 0, duration: 0.8, ease: "power2.out" }}, {C + 2.9});',
]
card_d = round(END - C, 2)

open('trailer/index.html', 'w').write(f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: 1920px; height: 1080px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #000; color: #f6ead2; font-family: Inter, sans-serif; }}
      #tag {{ position: absolute; left: 0; top: 64px; width: 1920px; text-align: center; z-index: 2; }}
      #tag-in {{ display: inline-block; font-size: 24px; font-weight: 700; letter-spacing: .3em; color: #fff; background: rgba(12,10,14,.62); padding: 12px 22px 12px 26px; border-radius: 999px; }}
      #tag-in i {{ display: inline-block; width: 12px; height: 12px; border-radius: 50%; background: #e8402c; margin-right: 14px; vertical-align: 1px; box-shadow: 0 0 10px rgba(232,64,44,.8); }}
      #card {{ {FULL}; z-index: 3; }}
      #card-in {{ {FULL}; background: linear-gradient(#120f1f 0%, #2a1a33 34%, #6a2f3a 52%, #c4673a 60.5%, #0e0b10 60.6%, #120d12 100%); }}
      #sky {{ position: absolute; left: 0; top: 0; width: 1920px; height: 654px; overflow: hidden; }}
      #glow {{ position: absolute; left: 460px; top: 330px; width: 1000px; height: 640px; border-radius: 50%; background: radial-gradient(closest-side, rgba(255,170,90,.55), rgba(255,120,60,.18) 55%, rgba(255,120,60,0)); }}
      #sun {{ position: absolute; left: 830px; top: 520px; width: 260px; height: 260px; border-radius: 50%; background: radial-gradient(circle at 50% 45%, #fff2cf 0%, #ffd27e 38%, #f59a45 78%, #e8743a 100%); box-shadow: 0 0 80px 30px rgba(255,170,90,.45); }}
      #sea {{ position: absolute; left: 0; top: 654px; width: 1920px; height: 426px; background: linear-gradient(rgba(240,140,70,.22), rgba(0,0,0,0) 40%); }}
      #road {{ position: absolute; left: 960px; top: 654px; width: 0; height: 0; border-left: 420px solid transparent; border-right: 420px solid transparent; border-top: 0; border-bottom: 426px solid rgba(255,255,255,.035); transform: translateX(-50%); }}
      .t {{ position: absolute; left: 160px; width: 1600px; text-align: center; }}
      .t span {{ display: inline-block; }}
      #t-name {{ top: 196px; font-family: 'Playfair Display', serif; font-style: italic; font-size: 156px; line-height: 1; color: #f8ecd4; text-shadow: 0 4px 40px rgba(0,0,0,.35); }}
      #t-line {{ top: 712px; font-size: 30px; font-weight: 400; letter-spacing: .02em; color: #f1dfc0; }}
      #t-cap {{ top: 774px; font-size: 28px; font-weight: 700; letter-spacing: .22em; color: #c4ad8c; }}
      #t-url {{ top: 884px; font-size: 40px; font-weight: 700; letter-spacing: .06em; color: #ffc46b; }}
    </style>
  </head>
  <body>
    <!-- Golden Hour Ride trailer, "One evening". Generated by ../build_trailer.py: edit that, not this. -->
    <div id="root" data-composition-id="main" data-start="0" data-duration="{END}" data-width="1920" data-height="1080">
{NL.join(vids)}
      <div id="tag" class="clip" data-start="0" data-duration="4.6" data-track-index="2"><span id="tag-in"><i></i>REAL GAMEPLAY</span></div>
      <div id="card" class="clip" data-start="{C}" data-duration="{card_d}" data-track-index="3" data-layout-allow-overlap><div id="card-in">
        <div id="sky"><div id="glow"></div><div id="sun"></div></div><div id="sea"></div><div id="road"></div>
        <div id="t-name" class="t"><span id="t-name-in">Golden Hour Ride</span></div>
        <div id="t-line" class="t"><span id="t-line-in">Ride into the evening, from your living room.</span></div>
        <div id="t-cap" class="t"><span id="t-cap-in">IN YOUR BROWSER &nbsp;·&nbsp; WITH A SMART TRAINER OR WITHOUT</span></div>
        <div id="t-url" class="t"><span id="t-url-in">golden-hour-ride.space.fast</span></div>
      </div></div>
      <audio id="away" class="clip" src="assets/away.wav" data-start="{OUT}" data-duration="5.5" data-track-index="5" data-volume="1.9"></audio>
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
print('trailer', round(END, 2), 's')
