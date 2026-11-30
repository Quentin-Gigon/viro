// Makes the ride's music and world sounds with ElevenLabs. Writes raw takes to tools/sound-raw/ (not kept in git);
// tools/finish-sounds.sh then trims and encodes them into assets/sound/.
//   node tools/make-sounds.mjs            everything not yet made
//   node tools/make-sounds.mjs birds      just that one, again
// Needs ELEVENLABS_API_KEY in the environment. Each call spends ElevenLabs credits.
import { writeFileSync, existsSync, mkdirSync } from 'node:fs';
const key = process.env.ELEVENLABS_API_KEY;
if (!key) { console.error('ELEVENLABS_API_KEY is not set'); process.exit(1); }
const dir = decodeURIComponent(new URL('./sound-raw/', import.meta.url).pathname); mkdirSync(dir, { recursive: true });
const only = process.argv.slice(2);
const post = async (url, body) => {
  const res = await fetch(url, { method: 'POST', headers: { 'xi-api-key': key, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(`ElevenLabs ${res.status}: ${await res.text()}`);
  return Buffer.from(await res.arrayBuffer());
};
// World sounds: short loops, each heard at one place on the road. (name, seconds, what to ask for)
const FX = [
  ['birds', 22, 'Gentle birdsong in an alpine meadow on a calm summer evening, a few songbirds, distant, no wind, no people, no music'],
  ['stream', 15, 'A small mountain stream running over stones, steady gentle water babble, close, no birds, no music'],
  ['cowbells', 20, 'Distant alpine cowbells, a few cows grazing far across a valley, soft irregular bells, quiet air, no music'],
  ['pines', 15, 'Soft wind moving through pine trees, gentle steady rustle, no birds, no music'],
  ['church', 14, 'A single distant village church bell tolling slowly four times across a valley, far away, soft echo, then quiet'],
  ['sheep', 18, 'A few sheep bleating now and then on an English hillside, distant, calm, light breeze, no music'],
  ['sea', 22, 'Atlantic waves breaking on rocks at the foot of a tall cliff, heard from the clifftop far above, deep slow rolling surf, a wave every few seconds, distant, no rain, no wind, no birds, no people, no music'],
  ['skylark', 22, 'A skylark singing high above an English hillside in summer, distant, continuous song, calm open air, no music'],
];
// Music: one slow piece per season, played on a loop with its end faded into its start by the ride.
const MUSIC = [
  ['music-golden', 150000, ['ambient instrumental for a slow bike ride at golden hour in the mountains', 'felt piano, warm sustained strings, soft pads', 'very calm, spacious, unhurried', 'D major', '66 bpm', 'one continuous texture with a simple recurring motif', 'even dynamics from start to finish, suitable for looping'],
    ['vocals', 'drums', 'percussion', 'big build', 'climax', 'dramatic ending', 'epic', 'electronic beats', 'fade in', 'fade out', 'silence']],
  ['music-christmas', 150000, ['ambient instrumental for a slow winter ride at dusk through snow', 'celesta, soft glockenspiel, felt piano, warm strings, very faint sleigh bells', 'cosy, magical, calm, unhurried', 'D major', '66 bpm', 'one continuous texture with a simple recurring motif', 'even dynamics from start to finish, suitable for looping'],
    ['vocals', 'choir', 'drums', 'big build', 'climax', 'jingle bells melody', 'famous carols', 'epic', 'fade in', 'fade out', 'silence']],
];
for (const [name, secs, text] of FX) {
  if (only.length ? !only.includes(name) : existsSync(dir + name + '.mp3')) continue;
  writeFileSync(dir + name + '.mp3', await post('https://api.elevenlabs.io/v1/sound-generation?output_format=mp3_44100_128', { text, duration_seconds: secs, prompt_influence: 0.5, loop: name !== 'church', model_id: 'eleven_text_to_sound_v2' }));
  console.log('made', name);
}
for (const [name, ms, yes, no] of MUSIC) {
  if (only.length ? !only.includes(name) : existsSync(dir + name + '.mp3')) continue;
  writeFileSync(dir + name + '.mp3', await post('https://api.elevenlabs.io/v1/music?output_format=mp3_44100_192', { model_id: 'music_v1', respect_sections_durations: true,
    composition_plan: { positive_global_styles: yes, negative_global_styles: no, sections: [0, 1, 2].map(i => ({ section_name: 'Part ' + (i + 1), positive_local_styles: ['calm', 'same instruments and level as the other parts'], negative_local_styles: ['ending', 'intro'], duration_ms: ms / 3, lines: [] })) } }));
  console.log('made', name);
}
