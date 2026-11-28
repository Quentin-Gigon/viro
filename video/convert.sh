#!/bin/sh
# Turns the recordings in raw/ into the trailer's assets: H.264 at 30 fps, and the ride's quiet sound lifted 20 dB.
# away.wav is the snow shot carrying on, muffled and fading, under the title card. Run from video/.
set -e
for n in golden leck mist rain pacer xmas; do
  ffmpeg -v error -y -i raw/$n.webm -r 30 -c:v libx264 -preset slow -crf 14 -pix_fmt yuv420p -af "volume=20dB,alimiter=limit=0.9" -c:a aac -b:a 256k -ar 48000 trailer/assets/$n.mp4
done
ffmpeg -v error -y -ss 7.1 -t 5.5 -i raw/xmas.webm -vn -af "volume=20dB,lowpass=f=1800,afade=t=in:d=0.4,afade=t=out:st=0.6:d=4.9,alimiter=limit=0.9" -ar 48000 trailer/assets/away.wav
# after rendering, bring the film to -14 LUFS:
#   ffmpeg -i trailer/renders/<latest>.mp4 -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -c:a aac -b:a 256k ../golden-hour-ride-trailer.mp4
