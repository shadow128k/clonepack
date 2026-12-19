"""Convert one Clone Hero song folder into a standalone FeedPak.

Timing is kept exactly as the Clone Hero chart has it (no re-alignment).
"""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

import yaml

from . import chart as chart_reader
from . import ini as ini_reader
from . import mid as mid_reader
from .notation import vocal_notation
from .feedpak import _KIT, _NAMES, _ORDER, _ORDER_KICKFIRST, pad_for

FEEDPAK_VERSION = "1.14.0"
_LANE_SF = {0: (0, 5), 1: (1, 1), 2: (2, 2), 3: (3, 3), 4: (4, 4), 5: (5, 1)}
_KEY_BASES = (24, 36, 48, 60, 72, 84)
_AUDIO_EXT = (".ogg", ".opus", ".mp3", ".wav", ".flac", ".m4a")


def _r(x):
    return round(float(x), 3)


def _find(folder, *names):
    for n in names:
        for f in os.listdir(folder):
            if f.lower() == n.lower():
                return os.path.join(folder, f)
    return None


# ---------------------------------------------------------------- arrangements
def _note(t, s, f, sus=0.0, **flags):
    out = {"t": _r(t), "s": s, "f": f}
    if sus > 0:
        out["sus"] = _r(sus)
    out.update({k: True for k, v in flags.items() if v})
    return out


def _guitar_notes(events):
    notes = []
    for e in events:
        for lane in e["lanes"]:
            s, f = _LANE_SF[lane]
            notes.append(_note(e["time"], s, f, e["sus"], ho=e["hopo"] and not e["tap"],
                               tp=e["tap"]))
    return notes


def link_slide(first, second):
    """Make `first` slide into `second` the way FeedBack stores a pitched slide: the first
    note holds until the second note starts, says which fret it slides to (sl) and is linked
    to the next note (ln). The second note is an ordinary note at the destination fret.
    (Nothing in Clone Hero charts has been found to trigger this yet; it is ready for when a
    chart marks slides.)"""
    first["sl"] = second["f"]
    first["ln"] = True
    first["sus"] = _r(max(0.0, second["t"] - first["t"]))
    return first


def unpitched_slide(note, target_fret, length):
    """A slide that just runs off towards `target_fret` with no following note (slu)."""
    note["slu"] = target_fret
    note["sus"] = _r(length)
    return note


def _pro_notes(events):
    notes = []
    for e in events:
        for string, fret, ch in e["notes"]:
            n = _note(e["time"], string, fret, e["sus"], mt=(ch == 3),
                      tp=(ch == 4), hm=(ch == 5))
            if ch == 2:                 # Rock Band "bend" note; it doesn't say how far
                n["bn"] = 1.0           # (one whole step is assumed)
            notes.append(n)
    return notes


def _key_notes(events):
    notes = []
    for e in events:
        p = e["pitch"] - 12
        base = max([b for b in _KEY_BASES if b <= p], default=None)
        s = _KEY_BASES.index(base) if base is not None else 0
        f = p - base if base is not None else max(0, p - 24)
        notes.append(_note(e["time"], s, f, e["sus"]))
    return notes


def _drum_notes(hits, score):
    out = []
    for h in sorted(hits, key=lambda h: (round(h["time"], 3), _ORDER_KICKFIRST.index(h["pad"]))):
        k = _KIT[h["pad"]]
        if score:
            s, f, mt = k[2]
            out.append(_note(h["time"], s, f, mt=mt))
        else:
            out.append(_note(h["time"], *k[1]))
    return out


def _dedupe(hits):
    seen, out = set(), []
    for h in hits:
        key = (round(h["time"], 3), h["pad"])
        if key not in seen:
            seen.add(key)
            out.append(h)
    return out


def _chordify(notes, templates, tmpl_ids):
    """Split flat notes into single notes + chords (2+ notes at the same time), with
    chord templates, hand shapes and fret-window anchors, the layout string instruments use."""
    groups = {}
    for n in notes:
        groups.setdefault(round(n["t"], 3), []).append(n)
    singles, chords, shapes = [], [], []
    times = sorted(groups)
    for i, t in enumerate(times):
        g = groups[t]
        if len(g) == 1:
            singles.append(g[0])
            continue
        g = sorted(g, key=lambda n: n["s"])
        frets = [-1] * 6
        for n in g:
            if 0 <= n["s"] < 6:
                frets[n["s"]] = n["f"]
        key = tuple(frets)
        if key not in tmpl_ids:
            tmpl_ids[key] = len(templates)
            templates.append({"name": "", "fingers": [-1] * 6, "frets": list(key), "arp": False})
        chords.append({"t": g[0]["t"], "id": tmpl_ids[key],
                       "notes": [{k: v for k, v in n.items() if k != "t"} for n in g]})
        longest = max(n.get("sus", 0) for n in g)
        nxt = times[i + 1] if i + 1 < len(times) else t + 1
        end = t + max(longest, min(0.25, max(0.05, nxt - t - 0.03)))
        shapes.append({"chord_id": tmpl_ids[key], "start_time": g[0]["t"],
                       "end_time": _r(min(end, max(nxt - 0.01, t + 0.05)) if longest == 0 else end),
                       "arp": False})
    anchors, lo = [], None
    for t in times:
        fr = [n["f"] for n in groups[t] if n["f"] > 0]
        if not fr:
            continue
        if lo is None or min(fr) < lo or max(fr) > lo + 3:
            lo = max(1, min(fr))
            anchors.append({"time": groups[t][0]["t"], "fret": lo, "width": 4})
    return singles, chords, shapes, anchors


def _arrangement(name, tuning, by_diff, make_notes, beats, anchors_fn=None, chordify=False):
    """by_diff: {difficulty 0-3: source events}. Top level = hardest difficulty."""
    diffs = sorted(by_diff)
    top = by_diff[diffs[-1]]
    arr = {"name": name, "tuning": tuning, "capo": 0, "notes": make_notes(top),
           "chords": [], "anchors": anchors_fn(top) if anchors_fn else [],
           "handshapes": [], "templates": [], "phrases": None, "beats": beats}
    if len(diffs) >= 2:
        last = max((n["t"] + n.get("sus", 0)) for n in arr["notes"]) if arr["notes"] else 0
        levels = []
        for i, d in enumerate(diffs):
            notes = make_notes(by_diff[d])
            levels.append({"difficulty": round(i * 100 / (len(diffs) - 1)),
                           "notes": notes, "chords": [],
                           "anchors": anchors_fn(by_diff[d]) if anchors_fn else [],
                           "handshapes": []})
        arr["phrases"] = [{"start_time": 0.0, "end_time": _r(last + 0.5),
                           "max_difficulty": 100, "levels": levels}]
    if chordify:
        templates, tmpl_ids = [], {}
        for part in [arr] + [l for ph in (arr["phrases"] or []) for l in ph["levels"]]:
            part["notes"], part["chords"], part["handshapes"], part["anchors"] = \
                _chordify(part["notes"], templates, tmpl_ids)
        arr["templates"] = templates
    return arr


def _drum_anchor(hits_notes):
    return [{"time": 0.0, "fret": 0, "width": 25}]


# --------------------------------------------------------------------- lyrics
_TAGS = re.compile(r"</?(?:color|size|b|i|u|sup|sub|align|alpha|mark)(?:[=\s][^>]*)?>", re.I)


def strip_tags(text):
    """Remove Clone Hero's display-only text tags such as <color=#FF0000>...</color>."""
    return _TAGS.sub("", text) if isinstance(text, str) else text


def clean_lyrics(raw):
    """raw: [(time, text)] -> [{t, d, w}] with line-end '+' markers."""
    syl = []   # (time, text, line_end_after)
    for t, text in sorted(raw, key=lambda r: r[0]):
        text = strip_tags(text)
        if text.strip() == "+":
            continue
        w = text.strip().lstrip("+").replace("^", "").replace("%", "").replace("$", "")
        w = w.replace("#", "").strip()
        if not w:
            if syl:
                syl[-1] = (syl[-1][0], syl[-1][1], True)
            continue
        syl.append((t, w, False))
    if syl:
        syl[-1] = (syl[-1][0], syl[-1][1], True)
    out = []
    for i, (t, w, end) in enumerate(syl):
        d = min(5.0, syl[i + 1][0] - t) if i + 1 < len(syl) else 0.5
        d = max(0.05, d)
        if end and not w.endswith("-") and not w.endswith("+"):
            w += "+"
        out.append({"t": _r(t), "d": _r(d), "w": w})
    return out


def pair_pitches(lyrics, notes):
    """Pair each syllable with the nearest unused vocal note within 100 ms."""
    used, out = set(), []
    for ly in lyrics:
        best, bd = None, 0.1001
        for i, (t, d, midi) in enumerate(notes):
            if i in used:
                continue
            dist = abs(t - ly["t"])
            if dist < bd:
                best, bd = i, dist
        if best is not None:
            used.add(best)
            out.append({"t": ly["t"], "d": ly["d"], "midi": notes[best][2]})
    return out


# ---------------------------------------------------------------------- audio
def _ffmpeg(path):
    if path:
        return path
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = os.path.join(os.getcwd(), "tools", "ffmpeg.exe")
    return local if os.path.isfile(local) else None


def _to_ogg(src, dst, ffmpeg):
    if src.lower().endswith(".ogg"):
        shutil.copyfile(src, dst)
        return
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", src, "-vn", "-c:a", "libvorbis",
                    "-q:a", "5", dst], check=True)


def _duration(path, ffmpeg):
    if not ffmpeg:
        return None
    r = subprocess.run([ffmpeg, "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


class NothingToPlay(Exception):
    """The song has no drums, pro guitar/bass or keys (and the five-fret switches are off)."""


def _gather_audio(folder, build, ffmpeg, log, rhythm_is_bass=False):
    """Copy/convert the song's audio into build/stems. Returns (stems, duration)."""
    files = {}
    for f in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(f)
        if ext.lower() in _AUDIO_EXT and os.path.getsize(os.path.join(folder, f)) > 2048 \
                and stem.lower() not in ("preview", "crowd"):
            files.setdefault(stem.lower(), os.path.join(folder, f))
    stems, duration = [], None
    (build / "stems").mkdir(exist_ok=True) if hasattr(build, "mkdir") else None
    if not files:
        raise RuntimeError("no audio found in the Clone Hero folder")
    if any(not p.lower().endswith(".ogg") for p in files.values()) and not ffmpeg:
        raise RuntimeError("FFmpeg is needed to convert this song's audio.")
    full = files.pop("song", None)
    if not full and len(files) == 1:       # a lone audio file is the whole song's mix
        full = files.popitem()[1]
    mix_only = False
    if not full and len(files) >= 2 and ffmpeg:
        mix_only = True                    # no song.ogg: the mix is all the tracks added together
    if (full and files and ffmpeg) or mix_only:
        # Clone Hero plays song.ogg together with the other tracks, so song.ogg alone is
        # only the backing. The "full" mix is all of them added together.
        srcs = ([full] if full else []) + list(files.values())
        cmd = [ffmpeg, "-y", "-v", "error"]
        for sp in srcs:
            cmd += ["-i", sp]
        cmd += ["-filter_complex", f"amix=inputs={len(srcs)}:normalize=0:duration=longest",
                "-c:a", "libvorbis", "-q:a", "5", os.path.join(build, "stems", "full.ogg")]
        subprocess.run(cmd, check=True)
        stems.append({"id": "full", "file": "stems/full.ogg", "default": True})
        if full:
            _to_ogg(full, os.path.join(build, "stems", "backing.ogg"), ffmpeg)
            stems.append({"id": "backing", "file": "stems/backing.ogg", "default": False})
        duration = _duration(full or next(iter(files.values())), ffmpeg)
    elif full:
        _to_ogg(full, os.path.join(build, "stems", "full.ogg"), ffmpeg)
        stems.append({"id": "full", "file": "stems/full.ogg", "default": True})
        duration = _duration(full, ffmpeg)
    if rhythm_is_bass and "rhythm" in files and "bass" not in files:
        files["bass"] = files.pop("rhythm")   # Clone Hero plays rhythm.ogg for the bass player
    for name, path in files.items():
        sid = re.sub(r"[^a-z0-9_]+", "_", name) or "stem"
        _to_ogg(path, os.path.join(build, "stems", f"{sid}.ogg"), ffmpeg)
        stems.append({"id": sid, "file": f"stems/{sid}.ogg", "default": not full})
        duration = duration or _duration(path, ffmpeg)
    log(f"  audio     {len(stems)} file(s)")
    return stems, duration


# ----------------------------------------------------------------------- main
def _apply_delay(data, d):
    """Shift everything by -d seconds so it lines up with the audio's own start.

    d > 0 means the audio starts d seconds after the chart's time zero (the song.ini 'delay'). Anything that would land before the audio is dropped.
    """
    def keep(items, get):
        return [i for i in items if get(i) >= -0.0005]
    for coll in ("drums_by_diff",):
        for diff, hits in data[coll].items():
            for h in hits:
                h["time"] -= d
            data[coll][diff] = keep(hits, lambda h: h["time"])
    for lanes in data["parts"].values():
        for diff, evs in lanes.items():
            for e in evs:
                e["time"] -= d
            lanes[diff] = keep(evs, lambda e: e["time"])
    for lanes in data.get("pro", {}).values():
        for diff, evs in lanes.items():
            for e in evs:
                e["time"] -= d
            lanes[diff] = keep(evs, lambda e: e["time"])
    for name, hn in data.get("harmony", {}).items():
        data["harmony"][name] = keep([(t - d, du, m) for t, du, m in hn], lambda x: x[0])
    for diff, evs in data["keys"].items():
        for e in evs:
            e["time"] -= d
        data["keys"][diff] = keep(evs, lambda e: e["time"])
    data["lyrics"] = keep([(t - d, w) for t, w in data["lyrics"]], lambda x: x[0])
    data["sections"] = keep([(t - d, strip_tags(n)) for t, n in data["sections"]], lambda x: x[0])
    data["vocal_notes"] = keep([(t - d, du, m) for t, du, m in data["vocal_notes"]],
                               lambda x: x[0])
    for inst in data["markers"].values():
        for key, spans in inst.items():
            inst[key] = [(max(0.0, a - d), b - d) for a, b in spans if b - d > 0]
    first_beats = [(t - d, dn) for t, dn in zip(data["beats"], data["downbeats"])]
    first_beats = [b for b in first_beats if b[0] >= -0.0005]
    data["beats"] = [b[0] for b in first_beats]
    data["downbeats"] = [b[1] for b in first_beats]


def convert(folder, out_path, ffmpeg=None, log=print, include_five_fret=False,
            include_five_lane_keys=False):
    """Convert a Clone Hero song folder to a FeedPak file at out_path."""
    ffmpeg = _ffmpeg(ffmpeg)
    mid_path = _find(folder, "notes.mid")
    chart_path = _find(folder, "notes.chart")
    ini_path = _find(folder, "song.ini")
    ini = ini_reader.parse(ini_path) if ini_path else {}
    five_hint = str(ini.get("five_lane_drums", "")).lower() in ("true", "1", "yes", "on")
    pro_hint = str(ini.get("pro_drums", "")).lower() in ("true", "1", "yes", "on")
    data = None
    if mid_path:
        try:
            data = mid_reader.parse(mid_path, five_lane=five_hint and not pro_hint)
        except Exception as exc:
            if not chart_path:
                raise
            log(f"  warning: MIDI unreadable ({exc}); using the .chart")
    if data is None:
        if not chart_path:
            raise FileNotFoundError("No notes.mid or notes.chart in the folder.")
        data = chart_reader.parse(chart_path)
    meta = data["song_meta"]
    try:
        delay = float(ini.get("delay", 0) or 0) / 1000.0
    except ValueError:
        delay = 0.0
    # The chart file's own "Offset" line is deliberately ignored (see README).
    if delay:
        log(f"  delay    {delay:+.3f} s applied")
        _apply_delay(data, delay)
    title = strip_tags(ini.get("name") or ini.get("title") or meta.get("Name") or os.path.basename(folder))
    artist = strip_tags(ini.get("artist") or meta.get("Artist") or "Unknown")

    # beat timeline
    bars, beats = 0, []
    for t, down in zip(data["beats"], data["downbeats"]):
        if down:
            bars += 1
        beats.append({"time": _r(t), "measure": bars if down else -1})

    tmp = tempfile.mkdtemp(prefix="ch2fp-")
    try:
        os.makedirs(os.path.join(tmp, "arrangements"))
        os.makedirs(os.path.join(tmp, "stems"))
        arrs, extras = [], {}

        def add(aid, display, typ, payload, tuning):
            with open(os.path.join(tmp, "arrangements", f"{aid}.json"), "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            arrs.append({"id": aid, "name": display, "file": f"arrangements/{aid}.json",
                         "tuning": tuning, "capo": 0, "type": typ})

        if not include_five_fret and data["parts"]:
            log("  five-fret guitar/bass left out (switch on to include)")
        for kind, display in (("lead", "Lead"), ("rhythm", "Rhythm"), ("bass", "Bass")):
            if include_five_fret and kind in data["parts"]:
                arr = _arrangement(display, [0] * 6, data["parts"][kind], _guitar_notes, beats,
                                   chordify=True)
                add(kind, display, "guitar", arr, [0] * 6)
                log(f"  {kind:<8} {len(arr['notes'])} notes")
        for key, display, typ in (("pro_guitar", "Lead", "guitar"),
                                  ("pro_bass", "Bass", "bass")):
            if data.get("pro", {}).get(key):
                arr = _arrangement(display, [0] * 6, data["pro"][key], _pro_notes, beats,
                                   chordify=True)
                add({"pro_guitar": "lead", "pro_bass": "bass"}[key], display, typ, arr, [0] * 6)
                log(f"  {key:<10} {len(arr['notes'])} notes")
        if include_five_lane_keys and data["parts"].get("keys_five"):
            arr = _arrangement("Keys (5-lane)", [0] * 6, data["parts"]["keys_five"],
                               _guitar_notes, beats)
            add("keys_five", "Keys (5-lane)", "guitar", arr, [0] * 6)
            log(f"  keys_five  {len(arr['notes'])} notes")
        if data["keys"]:
            tun = [-16, -9, -2, 5, 13, 20]
            arr = _arrangement("Keys", tun, data["keys"], _key_notes, beats)
            add("keys", "Keys", "piano", arr, tun)
            log(f"  keys     {len(arr['notes'])} notes")
        if data["drums_by_diff"] and any(data["drums_by_diff"].values()):
            fmt = data["drum_format"]
            by = {}
            for d, hits in data["drums_by_diff"].items():
                by[d] = _dedupe([dict(h, pad=pad_for(h, fmt)) for h in hits])
            arr = _arrangement("drums", [0] * 6, by, lambda h: _drum_notes(h, False),
                               beats, _drum_anchor)
            add("drums", "Drums", "drums", arr, [0] * 6)
            sc = _arrangement("drums_score", [0] * 6, by, lambda h: _drum_notes(h, True), beats)
            add("drums_score", "Drums Score", "drums_score", sc, [0] * 6)
            top = by[max(by)]
            used = [p for p in _ORDER if any(h["pad"] == p for h in top)]
            tab = {"version": 1, "name": "Drums",
                   "kit": [{"id": p, "name": _NAMES[p]} for p in used],
                   "hits": [{"t": _r(h["time"]), "p": h["pad"]} for h in sorted(
                       top, key=lambda h: (round(h["time"], 3), _ORDER_KICKFIRST.index(h["pad"])))]}
            with open(os.path.join(tmp, "drum_tab_drums.json"), "w", encoding="utf-8") as fh:
                json.dump(tab, fh, ensure_ascii=False, separators=(",", ":"))
            extras["drum_tab"] = "drum_tab_drums.json"
            log(f"  drums    {len(arr['notes'])} hits ({fmt}, {len(by)} difficulties)")

        with open(os.path.join(tmp, "song_timeline.json"), "w") as fh:
            json.dump({"version": 1, "beats": beats, "sections": [
                {"name": n, "number": i + 1, "time": _r(t)}
                for i, (t, n) in enumerate(data["sections"])]}, fh, separators=(",", ":"))
        extras["song_timeline"] = "song_timeline.json"

        lyrics = clean_lyrics(data["lyrics"])
        if lyrics:
            with open(os.path.join(tmp, "lyrics.json"), "w", encoding="utf-8") as fh:
                json.dump(lyrics, fh, ensure_ascii=False, separators=(",", ":"))
            extras["lyrics"] = "lyrics.json"
            pitch = pair_pitches(lyrics, data["vocal_notes"])
            if pitch:
                with open(os.path.join(tmp, "vocal_pitch.json"), "w") as fh:
                    json.dump({"version": 1, "notes": pitch}, fh, separators=(",", ":"))
                extras["vocal_pitch"] = "vocal_pitch.json"
            log(f"  lyrics   {len(lyrics)} syllables, {len(pitch) if lyrics else 0} with pitch")

        nota = vocal_notation(data["vocal_notes"], beats)
        if nota:
            with open(os.path.join(tmp, "notation_vocals.json"), "w", encoding="utf-8") as fh:
                json.dump(nota, fh, separators=(",", ":"))
            arrs.append({"id": "vocals", "name": "Vocals", "type": "vocals",
                         "notation": "notation_vocals.json"})
            log(f"  notation {len(nota['measures'])} bars of vocal sheet music")

        if data["markers"]:
            out_m = {"version": 1, "note": "Clone Hero markers, in seconds",
                     "instruments": {inst: {k: [{"start": _r(a), "end": _r(b)} for a, b in v]
                                            for k, v in kinds.items() if v}
                                     for inst, kinds in data["markers"].items()}}
            with open(os.path.join(tmp, "clonehero_markers.json"), "w") as fh:
                json.dump(out_m, fh, separators=(",", ":"))
            extras["x_clonehero_markers"] = "clonehero_markers.json"
            log("  markers  star power / solo / fills saved")

        if data.get("harmony"):
            with open(os.path.join(tmp, "clonehero_harmony.json"), "w") as fh:
                json.dump({"version": 1, "parts": {n: [{"t": _r(t), "d": _r(du), "midi": m}
                                                       for t, du, m in notes]
                                                  for n, notes in data["harmony"].items()}},
                          fh, separators=(",", ":"))
            extras["x_clonehero_harmony"] = "clonehero_harmony.json"
            log(f"  harmony  {', '.join(sorted(data['harmony']))}")

        if not arrs:
            raise NothingToPlay("no drums, pro guitar/bass or keys to play "
                                "(five-fret parts are off; use --five-fret to include them)")
        stems, duration = _gather_audio(
            folder, tmp, ffmpeg, log,
            rhythm_is_bass=bool(("bass" in data["parts"] or data.get("pro", {}).get("pro_bass"))
                                and "rhythm" not in data["parts"]))
        if "song_length" in ini and ini["song_length"].isdigit():
            duration = int(ini["song_length"]) / 1000.0
        if not duration:
            duration = max([b["time"] for b in beats] + [0]) + 2

        prev = next((os.path.join(folder, f) for f in sorted(os.listdir(folder))
                     if os.path.splitext(f)[0].lower() == "preview"
                     and f.lower().endswith(_AUDIO_EXT)), None)
        if prev:
            _to_ogg(prev, os.path.join(tmp, "preview.ogg"), ffmpeg)
            extras["preview"] = "preview.ogg"
            log("  preview   preview.ogg")
        elif ffmpeg and any(st["id"] == "full" for st in stems):
            ps = str(ini.get("preview_start_time", "0")).strip()
            start = max(0.0, int(ps) / 1000.0) if ps.lstrip("-").isdigit() else 0.0
            if duration and start > duration - 10:
                start = 0.0
            subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", "28",
                            "-i", os.path.join(tmp, "stems", "full.ogg"), "-vn",
                            "-c:a", "libvorbis", "-q:a", "4", os.path.join(tmp, "preview.ogg")],
                           check=True)
            extras["preview"] = "preview.ogg"
            log(f"  preview   cut 28 s from the mix at {start:.1f} s")

        cover = _find(folder, "album.png", "album.jpg", "album.jpeg")
        if cover:
            ext = os.path.splitext(cover)[1].lower()
            shutil.copyfile(cover, os.path.join(tmp, "cover" + ext))
            extras["cover"] = "cover" + ext

        manifest = {"feedpak_version": FEEDPAK_VERSION, "title": title, "artist": artist}
        if ini.get("album"):
            manifest["album"] = strip_tags(ini["album"])
        if str(ini.get("year", "")).strip().isdigit():
            manifest["year"] = int(ini["year"])
        manifest["duration"] = round(duration, 3)
        manifest["stems"] = [{"id": s["id"], "file": s["file"],
                              "default": "on" if s["default"] else "off"} for s in stems]
        # FeedBack's library re-sorts arrangements by name (Lead, Combo, Rhythm, Bass, then the
        # rest) but plays them by manifest position, so keep the manifest in that same order
        # or the library's instrument buttons start the wrong part.
        _prio = {"Lead": 0, "Combo": 1, "Rhythm": 2, "Bass": 3}
        manifest["arrangements"] = sorted(arrs, key=lambda a: _prio.get(a["name"], 99))
        manifest.update(extras)
        if ini:
            manifest["x_clonehero_ini"] = {k: strip_tags(v) for k, v in ini.items()}
        manifest["x_converted_from"] = "clone-hero"
        with open(os.path.join(tmp, "manifest.yaml"), "w", encoding="utf-8") as fh:
            yaml.safe_dump(manifest, fh, sort_keys=False, allow_unicode=True)

        part = out_path + ".part"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(tmp):
                for f in sorted(files):
                    p = os.path.join(root, f)
                    zf.write(p, os.path.relpath(p, tmp).replace(os.sep, "/"))
        for attempt in range(8):       # virus scanners/indexers can hold a new file briefly
            try:
                os.replace(part, out_path)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.5)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            os.remove(out_path + ".part")
        except OSError:
            pass
    return out_path
