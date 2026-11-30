#!/bin/sh
# Trims and encodes the raw ElevenLabs takes in tools/sound-raw/ into assets/sound/.
# World sounds: each brought to the same peak (-3 dB), so the ride sets how loud each one is. 96 kbit/s.
# Music: silence cut from both ends, levelled to -18 LUFS, 128 kbit/s. The ride fades the end into the start as it loops.
set -e
cd "$(dirname "$0")/.."
mkdir -p assets/sound
for n in birds stream cowbells pines church sheep skylark sea; do
  peak=$(ffmpeg -hide_banner -i tools/sound-raw/$n.mp3 -af volumedetect -f null /dev/null 2>&1 | sed -n 's/.*max_volume: \(-*[0-9.]*\) dB/\1/p')
  gain=$(echo "-3 - ($peak)" | bc -l)
  ffmpeg -v error -y -i tools/sound-raw/$n.mp3 -af "volume=${gain}dB" -c:a libmp3lame -b:a 96k assets/sound/$n.mp3
done
music() { ffmpeg -v error -y -ss $2 -to $3 -i tools/sound-raw/$1.mp3 -af "loudnorm=I=-18:TP=-2:LRA=11" -ar 44100 -c:a libmp3lame -b:a 128k assets/sound/$1.mp3; }
music music-golden 0.6 145.0
music music-christmas 0.1 147.6
