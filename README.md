# clonepack

Turns Clone Hero songs into FeedPak files (`.feedpak`) for FeedBack.

Give it one song folder, or a folder full of songs, and it writes one `.feedpak` per song.
Timing is kept exactly as the Clone Hero chart has it.

## Quick start

You need Python 3.9+ and, for most songs, [FFmpeg](https://ffmpeg.org/).

    pip install -r requirements.txt

    # one song
    python -m clonepack "C:\Songs\Artist - Title" "Artist - Title.feedpak" --ffmpeg C:\tools\ffmpeg.exe

    # a whole library (skips songs already converted; --limit 20 to try a few first)
    python -m clonepack "C:\Songs" "C:\Output" --ffmpeg C:\tools\ffmpeg.exe

FFmpeg is found automatically if it is on your PATH or in `tools\ffmpeg.exe`.

## What goes in the FeedPak

- **Drums**, all four difficulties, plus a drum score and drum tab (pro or 5-lane charts).
- **Pro guitar (Lead) and pro bass**, as chords and single notes. Muted notes, taps,
  harmonics and bends are kept.
- **Pro keys** (and, with `--five-lane-keys`, the simplified 5-lane keys).
- **Lyrics** with line breaks and pitch, vocal sheet music, and harmony vocals.
- **Audio:** a full mix (all tracks added together) plus each separate track, which you can
  mute in FeedBack. A short preview clip is used, or cut from the song if there isn't one.
- Beat map, section names, cover art, and every `song.ini` setting.
- Star power, solos and drum fills are saved in `clonehero_markers.json`; harmony vocals in
  `clonehero_harmony.json`; the `song.ini` settings under `x_clonehero_ini` in the manifest.

Ordinary five-fret guitar/bass/rhythm notes are left out unless you pass `--five-fret`.
A song with no drums, pro guitar/bass or keys (and no `--five-fret`) is skipped, since there
would be nothing to play.

## Options

| Option | What it does |
| --- | --- |
| `--ffmpeg PATH` | where FFmpeg is |
| `--five-fret` | also copy the ordinary five-fret guitar, bass and rhythm notes |
| `--five-lane-keys` | also copy the simplified 5-lane keys part |
| `--overwrite` | folder mode: redo songs that were already converted |
| `--limit N` | folder mode: stop after N songs |

## How it was made

Written from scratch from the public Clone Hero formats (`.chart`, MIDI, `song.ini`), the
FeedPak layout, and a plain-language description of what such a converter should do. It does
not contain code from any other Clone Hero converter.

## Known gaps

- Pro guitar/bass **slides** and strum directions are not carried over (no marker for them
  has been found in Rock Band charts). The code to write slides is ready if one is found.
- **Bends** are marked, but Rock Band does not say how far, so each is set to a whole step.
- Song `delay` is added to every note time (so a negative delay moves notes earlier). Checked against the real drum audio of one song (about 7 times better alignment than the opposite direction).
- The `.chart` file's own `Offset` line is ignored (only the `song.ini` delay is used); this is a
  guess and unconfirmed on a song with notes.
- Tested on a limited set of songs.

## Tests

    python tests/test_readers.py

## Licence

MIT, see `LICENSE`.
