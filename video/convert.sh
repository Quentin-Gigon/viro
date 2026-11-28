#!/bin/sh
# Turns the recordings in raw/ into the trailer's assets: H.264 at 30 fps, and the ride's quiet sound lifted 20 dB.
set -e
for n in valley dive sayrain mist leck xmas end; do
  ffmpeg -v error -y -i raw/$n.webm -r 30 -c:v libx264 -preset slow -crf 14 -pix_fmt yuv420p -af "volume=20dB,alimiter=limit=0.9" -c:a aac -b:a 256k -ar 48000 trailer/assets/$n.mp4
done
# after rendering, bring the film to -14 LUFS:
#   ffmpeg -i trailer/renders/<latest>.mp4 -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -c:a aac -b:a 256k ../golden-hour-ride-trailer.mp4
# The music: music14.mp3 from "This Little Thing" is a 27.5 s clip looped with hard restarts. Start it at 0 so the
# only restart lands on the cut to the last shot (27.5 s), then fade out:
#   ffmpeg -i <this-little-thing>/assets/music14.mp3 -filter_complex "[0:a]atrim=0:27.5,afade=t=out:st=27.32:d=0.18[a];[0:a]atrim=27.5:36.2,asetpts=PTS-STARTPTS,afade=t=in:d=0.08[b];[a][b]concat=n=2:v=0:a=1,volume=12dB,afade=t=out:st=32.6:d=3.4,alimiter=limit=0.95" -ar 48000 trailer/assets/music-bed.wav
