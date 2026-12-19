# clonepack

Turns a Clone Hero song folder into a FeedPak.

Reads `notes.mid` (or `notes.chart`), `song.ini`, the audio and `album.*`, and writes one
`.feedpak` with lead, bass, rhythm and keys parts, drums (all four difficulties, plus a
drum score and drum tab), lyrics with pitch, the beat map, the audio and the cover.
Timing is kept exactly as the Clone Hero chart has it.

    pip install -r requirements.txt
    python -m clonepack "<song folder>" "<output.feedpak>" --ffmpeg path\to\ffmpeg.exe

FFmpeg is only needed when the song's audio is not already `.ogg`.

## How it was made

Written from scratch from the public Clone Hero formats (`.chart`, MIDI, `song.ini`), the
FeedPak layout, and a plain-language description of what such a converter should do. It does
not contain code from any other Clone Hero converter.

## Known gaps

- Song delay / chart offset is not applied.
- Song sections are left empty; vocal sheet music is not written.
- Only checked on a handful of songs.

## Licence

MIT, see `LICENSE`.
