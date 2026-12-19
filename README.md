# clonepack

Turns a Clone Hero song folder into a FeedPak.

Reads `notes.mid` (or `notes.chart`), `song.ini`, the audio and `album.*`, and writes one
`.feedpak` with pro guitar, pro bass, pro keys, drums (all four difficulties, plus a
drum score and drum tab), lyrics with pitch, the beat map, the audio and the cover.
Ordinary five-fret guitar/bass/rhythm notes are left out unless you pass `--five-fret`;
the simplified 5-lane keys part only with `--five-lane-keys`.
Point it at a folder of songs instead of one song to convert them all (`--limit N` to try a few).
Star power, solos and drum fills go in `clonehero_markers.json`, harmony vocals in
`clonehero_harmony.json`, and every `song.ini` key in the manifest under `x_clonehero_ini`.
Timing is kept exactly as the Clone Hero chart has it.

    pip install -r requirements.txt
    python -m clonepack "<song folder>" "<output.feedpak>" --ffmpeg path\to\ffmpeg.exe

FFmpeg is only needed when the song's audio is not already `.ogg`.

## How it was made

Written from scratch from the public Clone Hero formats (`.chart`, MIDI, `song.ini`), the
FeedPak layout, and a plain-language description of what such a converter should do. It does
not contain code from any other Clone Hero converter.

## Known gaps

- Pro guitar/bass slides, bends and strum directions are not carried over.
- Only checked on a handful of songs.

## Licence

MIT, see `LICENSE`.
