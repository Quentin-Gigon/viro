// Generates the trailer's soundtrack with ElevenLabs Music: one continuous piece, one key and one tempo, scored to the
// cuts in build_trailer.py, so the turn into the Christmas shot and back out again are written into the music, not cut.
// usage: node video/music.mjs [out.mp3]     (default video/trailer/assets/score.mp3)
// Needs ELEVENLABS_API_KEY in the environment. Each call spends ElevenLabs credits.
import { writeFileSync } from 'node:fs';
const out = process.argv[2] || decodeURIComponent(new URL('./trailer/assets/score.mp3', import.meta.url).pathname);
const key = process.env.ELEVENLABS_API_KEY;
if (!key) { console.error('ELEVENLABS_API_KEY is not set'); process.exit(1); }
const ms = s => Math.round(s * 1000);
// (name, from, to, what it does) in trailer seconds. Sections must each be 3 s or more.
const PLAN = [
  ['Valley', 0, 9.0, ['soft opening', 'felt piano and warm sustained strings', 'a gentle swell, like the sun coming over a hill', 'wide and open']],
  ['Golden hour', 9.0, 19.8, ['a simple, beautiful melody on piano', 'strings carry it', 'a light steady pulse, flowing like riding downhill', 'warm, hopeful']],
  ['Into Christmas', 19.8, 22.8, ['the melody softens and lifts', 'a celesta and glockenspiel shimmer enters', 'faint sleigh bells fade in', 'snow beginning to fall, same key and tempo']],
  ['Christmas', 22.8, 27.5, ['the same melody, now on celesta and glockenspiel', 'gentle sleigh bells', 'pizzicato strings', 'cosy, magical, winter dusk', 'never jingle-bells pastiche']],
  ['Out of Christmas', 27.5, 31.0, ['the bells fall away', 'warm strings swell back in under the piano', 'returning to the golden theme', 'a feeling of homecoming']],
  ['Have a go', 31.0, 36.0, ['the melody resolves', 'final warm chord on piano and strings', 'rings out softly', 'clean, definite ending']],
];
const body = {
  model_id: 'music_v1',
  respect_sections_durations: true,
  composition_plan: {
    positive_global_styles: ['instrumental cinematic score for a cycling game trailer', 'golden hour in the mountains', 'felt piano, warm strings, gentle', 'D major', '84 bpm', 'one continuous piece, one theme throughout', 'emotional but understated'],
    negative_global_styles: ['vocals', 'singing', 'choir', 'heavy drums', 'big drops', 'epic trailer hits', 'electronic beats', 'corporate stock music', 'key change', 'tempo change'],
    sections: PLAN.map(([name, a, b, styles]) => ({ section_name: name, positive_local_styles: styles, negative_local_styles: ['abrupt change', 'silence'], duration_ms: ms(b - a), lines: [] })),
  },
};
const res = await fetch('https://api.elevenlabs.io/v1/music?output_format=mp3_44100_192', {
  method: 'POST', headers: { 'xi-api-key': key, 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});
if (!res.ok) { console.error(`ElevenLabs ${res.status}: ${await res.text()}`); process.exit(1); }
writeFileSync(out, Buffer.from(await res.arrayBuffer()));
console.log(`wrote ${out}`);
