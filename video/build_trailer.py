#!/usr/bin/env python3
"""Builds the Golden Hour Ride trailer as a HyperFrames project in trailer/.
Styled on James's YouTube video (the part after "it's beautiful"): real gameplay ridden fast, the road diving into the
valley with the peaks ahead, and a few short lines of serif type laid over the ride itself, ending with "Have a go."
over the last light. No separate end card. The music is the bed from that video (music14.mp3 of "This Little Thing",
from 17 s in, the part under "it's beautiful"), with the ride's own wind, rain and sleigh bells under it.
Record first (node record.mjs), then ./convert.sh, then from video/:
    python3 build_trailer.py && cd trailer && npm run check && npm run render"""
# (start in the trailer, clip, where in the clip to start). Each shot runs until the next begins.
CUTS = [(0, 'valley', 0.3), (5.2, 'dive', 1.0), (9.0, 'sayrain', 1.4), (15.4, 'mist', 2.0), (18.6, 'leck', 5.0), (22.8, 'xmas', 0.2), (27.4, 'end', 0.8)]
END = 36.0
GAME = 0.5            # the ride's own sound sits under the music
VOL = {'sayrain': 0.5, 'mist': 0.8, 'xmas': 1.9}   # rain is loud and the snow quiet; the sleigh should carry
FULL = 'position:absolute;left:0;top:0;width:1920px;height:1080px'
NL = '\n'

# The words: (id, start, end, [(class, text), ...]). Lines in one group come in a beat apart.
WORDS = [
    ('w1', 5.8, 8.7, [('big', 'A ride at golden hour.'), ('sub', 'From your living room.')]),
    ('w2', 9.5, 15.0, [('big', 'God mode.'), ('sub', 'Say &ldquo;rain&rdquo;. It rains.')]),
    ('w3', 19.2, 22.5, [('big', 'A real hill.'), ('sub', 'Drawn by a laser, fired from a plane.')]),
    ('w4', 23.4, 27.1, [('big', 'And at Christmas, it snows.')]),
]
END_AT = 28.4           # "Have a go." and what follows, over the last shot until the end

vids = []
for i, (t0, clip, m0) in enumerate(CUTS):
    t1 = CUTS[i + 1][0] if i + 1 < len(CUTS) else END
    vids.append(f'      <video id="v-{clip}" class="clip" src="assets/{clip}.mp4" data-has-audio="true" data-volume="{round(GAME * VOL.get(clip, 1), 2)}" playsinline data-start="{t0}" data-duration="{round(t1 - t0, 2)}" data-media-start="{m0}" data-track-index="0" style="{FULL};object-fit:cover;z-index:1"></video>')

els, tl = [], []
for gid, a, b, lines in WORDS:
    inner = ''.join(f'<div class="{cls}"><span id="{gid}-{k}">{txt}</span></div>' for k, (cls, txt) in enumerate(lines))
    els.append(f'      <div id="{gid}" class="clip words" data-start="{a}" data-duration="{round(b - a, 2)}" data-track-index="2">{inner}</div>')
    for k in range(len(lines)):
        tl.append(f'tl.fromTo("#{gid}-{k}", {{ opacity: 0, y: 14 }}, {{ opacity: 1, y: 0, duration: 0.7, ease: "power2.out" }}, {round(a + k * 0.75, 2)});')
        tl.append(f'tl.to("#{gid}-{k}", {{ opacity: 0, duration: 0.4, ease: "power1.in" }}, {round(b - 0.45, 2)});')
# the closing words
fin = [('f0', 'big end', 'Have a go.'), ('f1', 'body', 'Free, in your browser. With a smart trainer, or without.'), ('f2', 'url', 'golden-hour-ride.space.fast')]
inner = ''.join(f'<div class="{cls}"><span id="{fid}">{txt}</span></div>' for fid, cls, txt in fin)
els.append(f'      <div id="fin" class="clip words" data-start="{END_AT}" data-duration="{round(END - END_AT, 2)}" data-track-index="2">{inner}</div>')
for k, (fid, _, _) in enumerate(fin):
    tl.append(f'tl.fromTo("#{fid}", {{ opacity: 0, y: 14 }}, {{ opacity: 1, y: 0, duration: 0.9, ease: "power2.out" }}, {round(END_AT + [0, 1.1, 2.0][k], 2)});')
# the last second goes to black
els.append(f'      <div id="black" class="clip" data-start="{END - 1.2}" data-duration="1.2" data-track-index="4"><div id="black-in"></div></div>')
tl.append(f'tl.fromTo("#black-in", {{ opacity: 0 }}, {{ opacity: 1, duration: 1.1, ease: "power1.in" }}, {round(END - 1.2, 2)});')

open('trailer/index.html', 'w').write(f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: 1920px; height: 1080px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #000; color: #f4ede1; font-family: Inter, sans-serif; }}
      /* a warm shadow along the bottom and left, so the words sit on the picture without a box */
      #shade {{ {FULL}; z-index: 2; background: linear-gradient(90deg, rgba(20,13,8,.5), rgba(20,13,8,0) 55%), linear-gradient(0deg, rgba(20,13,8,.72), rgba(20,13,8,0) 38%); }}
      .words {{ position: absolute; left: 196px; top: 520px; width: 1500px; z-index: 3; text-shadow: 0 2px 26px rgba(0,0,0,.45); }}
      .words span {{ display: inline-block; }}
      .big {{ font-family: 'EB Garamond', serif; font-size: 112px; line-height: 1.04; letter-spacing: -.01em; }}
      .big.end {{ font-size: 156px; }}
      .sub {{ font-family: 'EB Garamond', serif; font-style: italic; font-size: 56px; line-height: 1.25; margin-top: 18px; color: #efe4d2; }}
      .body {{ font-size: 34px; line-height: 1.4; margin-top: 30px; color: #ece3d4; }}
      .url {{ font-family: 'EB Garamond', serif; font-style: italic; font-size: 60px; margin-top: 26px; color: #ffd39a; }}
      #fin {{ top: 440px; }}
      #black {{ {FULL}; z-index: 5; }} #black-in {{ {FULL}; background: #000; }}
    </style>
  </head>
  <body>
    <!-- Golden Hour Ride trailer. Generated by ../build_trailer.py: edit that, not this. -->
    <div id="root" data-composition-id="main" data-start="0" data-duration="{END}" data-width="1920" data-height="1080">
{NL.join(vids)}
      <audio id="music" class="clip" src="assets/music-bed.wav" data-start="0" data-duration="{END}" data-track-index="6" data-volume="1"></audio>
      <div id="shade" class="clip" data-start="5.2" data-duration="{round(END - 5.2, 2)}" data-track-index="1"></div>
{NL.join(els)}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      (() => {{
      const tl = gsap.timeline({{ paused: true }});
      tl.fromTo("#shade", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.8 }}, 5.2);
      {(NL + '      ').join(tl)}
      tl.to({{}}, {{ duration: 0.01 }}, {round(END - 0.02, 2)});
      window.__timelines["main"] = tl;
      }})();
    </script>
  </body>
</html>
""")
print('trailer', END, 's')
