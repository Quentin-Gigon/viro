#!/bin/sh
# Turns the recordings in raw/ into the trailer's assets: H.264 at 30 fps, and the ride's quiet sound lifted 20 dB.
set -e
for n in valley dive sayrain mist leck xmas end; do
  ffmpeg -v error -y -i raw/$n.webm -r 30 -c:v libx264 -preset slow -crf 14 -pix_fmt yuv420p -af "volume=20dB,alimiter=limit=0.9" -c:a aac -b:a 256k -ar 48000 trailer/assets/$n.mp4
done
# after rendering, bring the film to -14 LUFS:
#   ffmpeg -i trailer/renders/<latest>.mp4 -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -c:a aac -b:a 256k ../golden-hour-ride-trailer.mp4
# The music is made by: node music.mjs  (ElevenLabs, writes trailer/assets/score.mp3)
