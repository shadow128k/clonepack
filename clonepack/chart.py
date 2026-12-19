"""Read a Clone Hero .chart file."""
import re
from .timemap import TimeMap
from .parts import DIFFS, OPEN, guitar_events

_LINE = re.compile(r"^(\d+)\s*=\s*(\w+)\s*(.*)$")
_LANES = {0: "kick", 1: "red", 2: "yellow", 3: "blue", 4: "orange", 5: "green"}
_PART_SUFFIX = {"Single": "lead", "DoubleBass": "bass", "DoubleRhythm": "rhythm",
                "Keyboard": "keys_five"}


def _sections(text):
    cur, out = None, {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "{":
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = out.setdefault(line[1:-1], [])
        elif line == "}":
            cur = None
        elif cur is not None:
            cur.append(line)
    return out


def _meta(lines):
    meta = {}
    for line in lines:
        if "=" in line:
            k, v = line.split("=", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta


def _notes(lines):
    out = []
    for line in lines:
        m = _LINE.match(line)
        if m and m[2] == "N":
            p = m[3].split()
            if p:
                out.append((int(m[1]), int(p[0]), int(p[1]) if len(p) > 1 else 0))
    return out


def _drum_hits(raw, five):
    cym = {}
    for t, code, _ in raw:
        if code in (66, 67, 68):
            cym.setdefault(t, set()).add(code - 64)
    drums = []
    for t, code, _ in raw:
        if code == 32:
            drums.append(dict(tick=t, lane="kick", cymbal=False, double_kick=True))
        elif code in _LANES:
            is_cym = (not five) and code in cym.get(t, ())
            drums.append(dict(tick=t, lane=_LANES[code], cymbal=is_cym, double_kick=False))
    drums.sort(key=lambda d: d["tick"])
    return drums


def parse(path):
    text = open(path, "rb").read().decode("utf-8-sig", errors="replace")
    sec = _sections(text)
    meta = _meta(sec.get("Song", []))
    res = int(float(meta.get("Resolution", 192) or 192))
    tempos, sigs = [], []
    for line in sec.get("SyncTrack", []):
        m = _LINE.match(line)
        if not m:
            continue
        tick, kind, rest = int(m[1]), m[2], m[3].split()
        if kind == "B" and rest:
            tempos.append((tick, round(60e9 / int(rest[0]))))
        elif kind == "TS" and rest:
            sigs.append((tick, int(rest[0]), 2 ** int(rest[1]) if len(rest) > 1 else 4))
    tm = TimeMap(res, tempos, sigs)

    drum_raw = {d: _notes(sec.get(f"{n}Drums", [])) for n, d in DIFFS.items()}
    five = any(c == 5 for raw in drum_raw.values() for _, c, _ in raw) or \
        meta.get("Drums", "").lower() == "five"
    drums_by_diff = {d: _drum_hits(raw, five) for d, raw in drum_raw.items() if raw}
    for hits in drums_by_diff.values():
        for h in hits:
            h["time"] = tm.seconds(h["tick"])
    drums = drums_by_diff.get(3, [])

    parts = {}
    for name, sec_lines in sec.items():
        for dname, d in DIFFS.items():
            if not name.startswith(dname):
                continue
            kind = _PART_SUFFIX.get(name[len(dname):])
            if not kind:
                continue
            raw = _notes(sec_lines)
            force = {t for t, c, _ in raw if c == 5}
            tap = {t for t, c, _ in raw if c == 6}
            notes = [(t, OPEN if c == 7 else c, ln) for t, c, ln in raw if c in (0, 1, 2, 3, 4, 7)]
            if notes:
                parts.setdefault(kind, {})[d] = guitar_events(
                    notes, lambda t, f=force: t in f, lambda t: False,
                    lambda t, k=tap: t in k, res, tm)
    if "bass" not in parts and "rhythm" in parts:   # rhythm stands in for a missing bass
        parts["bass"] = parts.pop("rhythm")

    markers = {}
    kinds = {"Single": "lead", "DoubleBass": "bass", "DoubleRhythm": "rhythm",
             "Drums": "drums", "Keyboard": "keys"}
    for dname in ("Expert", "Hard", "Medium", "Easy"):        # hardest chart that has any
        for suffix, inst in kinds.items():
            lines = sec.get(dname + suffix)
            if not lines or inst in markers:
                continue
            m = markers.setdefault(inst, {"star_power": [], "solos": [], "fills": []})
            for line in lines:
                mm = _LINE.match(line)
                if mm and mm[2] == "S" and len(mm[3].split()) >= 2:
                    kind, ln = (int(x) for x in mm[3].split()[:2])
                    a, b = int(mm[1]), int(mm[1]) + ln
                    key = "star_power" if kind == 2 else "fills" if kind == 64 else None
                    if key and (key != "fills" or inst == "drums"):
                        m[key].append((tm.seconds(a), tm.seconds(b)))
    solo_start = None
    lyrics, sections = [], []
    for line in sec.get("Events", []):
        m = _LINE.match(line)
        if m and m[2] == "E":
            ev = m[3].strip().strip('"')
            if ev.startswith("lyric "):
                lyrics.append((tm.seconds(int(m[1])), ev[6:]))
            elif ev == "solo":
                solo_start = tm.seconds(int(m[1]))
            elif ev == "soloend" and solo_start is not None:
                markers.setdefault("lead", {"star_power": [], "solos": [], "fills": []})
                markers["lead"]["solos"].append((solo_start, tm.seconds(int(m[1]))))
                solo_start = None
            elif ev == "phrase_end":
                lyrics.append((tm.seconds(int(m[1])) - 1e-4, ""))
            elif ev.startswith("section "):
                sections.append((tm.seconds(int(m[1])), ev[8:].strip()))

    last = max([d["tick"] for hits in drums_by_diff.values() for d in hits] +
               [e["tick"] for p in parts.values() for lst in p.values() for e in lst] + [0])
    beats, downs = tm.beats(last + 16 * res)    # run four bars past the last note
    return dict(song_meta=meta, resolution=res, timemap=tm, beats=beats, downbeats=downs,
                drums=drums, drums_by_diff=drums_by_diff,
                drum_format="five" if five else "pro", parts=parts,
                keys={}, pro={}, harmony={}, sections=sections, lyrics=lyrics, vocal_notes=[],
                offset=float(meta.get("Offset", 0) or 0),
                markers={k: v for k, v in markers.items() if any(v.values())})
