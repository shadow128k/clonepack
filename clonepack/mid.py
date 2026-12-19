"""Read a Clone Hero / Rock Band style MIDI file."""
import re
import struct
from .timemap import TimeMap
from .parts import DIFFS, OPEN, guitar_events, key_events

_BASE = {3: 96, 2: 84, 1: 72, 0: 60}
_TOM_MARK = {110: "yellow", 111: "blue", 112: "green"}
_KEY_TRACK = {"PART REAL_KEYS_X": 3, "PART REAL_KEYS_H": 2,
              "PART REAL_KEYS_M": 1, "PART REAL_KEYS_E": 0}


def _vlq(b, i):
    v = 0
    while True:
        c = b[i]; i += 1
        v = (v << 7) | (c & 0x7F)
        if not c & 0x80:
            return v, i


def _tracks(b):
    if b[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    _, ntr, div = struct.unpack(">HHH", b[8:14])
    if div & 0x8000:
        raise ValueError("SMPTE timing not supported")
    i, out = 8 + struct.unpack(">I", b[4:8])[0], []
    while i + 8 <= len(b):
        cid, ln = b[i:i + 4], struct.unpack(">I", b[i + 4:i + 8])[0]
        body = b[i + 8:i + 8 + ln]; i += 8 + ln
        if cid != b"MTrk":
            continue
        tick, p, status, evs = 0, 0, 0, []
        try:
            while p < len(body):
                d, p = _vlq(body, p); tick += d
                if body[p] & 0x80:
                    status = body[p]; p += 1
                if status == 0xFF:
                    typ = body[p]; ln2, p = _vlq(body, p + 1)
                    evs.append((tick, "meta", typ, body[p:p + ln2], 0)); p += ln2
                elif status in (0xF0, 0xF7):
                    ln2, p = _vlq(body, p); p += ln2
                else:
                    n = 1 if status >> 4 in (0xC, 0xD) else 2
                    if status >> 4 in (8, 9):
                        on = (status >> 4 == 9 and body[p + 1] > 0)
                        evs.append((tick, "on" if on else "off", body[p], body[p + 1], status & 15))
                    p += n
        except IndexError:
            pass                      # a cut-off track: keep what was read
        out.append(evs)
    return div, out


def _spans(evs):
    """note number -> [(start, end)]; a note never closed lasts forever."""
    open_, out = {}, {}
    for t, kind, a, _, *_c in evs:
        if kind == "on":
            open_.setdefault(a, t)
        elif kind == "off" and a in open_:
            out.setdefault(a, []).append((open_.pop(a), t))
    for a, t in open_.items():
        out.setdefault(a, []).append((t, 10 ** 12))
    return out


def _in(spans, a):
    lst = spans.get(a, [])
    return lambda t: any(s <= t < e for s, e in lst)


def _text(raw):
    return raw.decode("utf-8", errors="replace").strip()


def _drum_track(evs, five_hint):
    spans = _spans(evs)
    five = five_hint or any(k == "on" and a in (101, 89, 77, 65) for _, k, a, _, *_c in evs)
    toms = {c: _in(spans, n) for n, c in _TOM_MARK.items()}
    names = ["kick", "red", "yellow", "blue", "orange", "green"] if five else \
        ["kick", "red", "yellow", "blue", "green"]
    by_diff = {}
    for d, base in _BASE.items():
        hits = []
        for t, kind, a, _, *_c in evs:
            if kind != "on":
                continue
            if a == base - 1:
                hits.append(dict(tick=t, lane="kick", cymbal=False, double_kick=True))
            elif base <= a < base + len(names):
                lane = names[a - base]
                cym = (not five) and lane in toms and not toms[lane](t)
                hits.append(dict(tick=t, lane=lane, cymbal=cym, double_kick=False))
        if hits:
            by_diff[d] = sorted(hits, key=lambda h: h["tick"])
    return by_diff, five


def _guitar_track(evs, res, tm):
    spans = _spans(evs)
    taps = _in(spans, 104)
    out = {}
    for d, base in _BASE.items():
        notes = []
        for lane_note, lane in [(base + i, i) for i in range(5)] + [(base - 1, OPEN)]:
            for s, e in spans.get(lane_note, []):
                notes.append((s, lane, e - s if e < 10 ** 11 and e - s > res // 4 else 0))
        if notes:
            out[d] = guitar_events(notes, _in(spans, base + 5), _in(spans, base + 6),
                                   taps, res, tm)
    return out


_PRO_BASE = {3: 96, 2: 72, 1: 48, 0: 24}


def _pro_track(evs, tm, max_strings):
    """Rock Band pro guitar/bass: notes base..base+5 are strings (low to high),
    velocity-100 is the fret, channel carries the note style."""
    out = {}
    pending = {}
    notes = {d: [] for d in _PRO_BASE}
    for t, kind, a, vel, *rest in evs:
        ch = rest[0] if rest else 0
        if kind == "on":
            pending[a] = (t, vel, ch)
        elif kind == "off" and a in pending:
            st, v, c = pending.pop(a)
            for d, base in _PRO_BASE.items():
                if base <= a < base + max_strings and 100 <= v <= 122:
                    notes[d].append((st, a - base, v - 100, t - st, c))
    for d, lst in notes.items():
        if not lst:
            continue
        by = {}
        for st, string, fret, ln, c in sorted(lst):
            by.setdefault(st, []).append((string, fret, c, ln))
        evs_out = []
        for st in sorted(by):
            sus = max(tm.seconds(st + n[3]) - tm.seconds(st) if n[3] > tm.resolution // 4 else 0.0
                      for n in by[st])
            evs_out.append({"tick": st, "time": tm.seconds(st), "sus": sus,
                            "notes": [(n[0], n[1], n[2]) for n in by[st]]})
        out[d] = evs_out
    return out


_MARKER_TRACKS = {"PART DRUMS": "drums", "PART GUITAR": "lead", "T1 GEMS": "lead",
                  "PART BASS": "bass", "PART RHYTHM": "rhythm", "PART KEYS": "keys",
                  "PART REAL_KEYS_X": "keys", "PART VOCALS": "vocals", "VOCALS": "vocals"}


def _markers(named, tm):
    """Star power (note 116), solo (103) and drum fill (120) spans, in seconds."""
    out = {}
    for tname, inst in _MARKER_TRACKS.items():
        if tname not in named:
            continue
        sp = _spans(named[tname])
        m = out.setdefault(inst, {"star_power": [], "solos": [], "fills": []})
        for key, note in (("star_power", 116), ("solos", 103), ("fills", 120)):
            if key == "fills" and inst != "drums":
                continue
            for a, b in sp.get(note, []):
                if b < 10 ** 11:
                    item = (tm.seconds(a), tm.seconds(b))
                    if item not in m[key]:
                        m[key].append(item)
    return {k: v for k, v in out.items() if any(v.values())}


def parse(path, five_lane=False):
    div, tracks = _tracks(open(path, "rb").read())
    tempos, sigs, named = [], [], {}
    for evs in tracks:
        name = None
        for t, kind, a, b, *_c in evs:
            if kind == "meta" and a == 3 and name is None:
                name = _text(b)
            elif kind == "meta" and a == 0x51 and len(b) == 3:
                tempos.append((t, int.from_bytes(b, "big")))
            elif kind == "meta" and a == 0x58 and len(b) >= 2:
                sigs.append((t, b[0], 2 ** b[1]))
        if name:
            named.setdefault(name.upper(), evs)
    tm = TimeMap(div, tempos, sigs)

    drums_by_diff, five = {}, False
    if "PART DRUMS" in named:
        drums_by_diff, five = _drum_track(named["PART DRUMS"], five_lane)
    for hits in drums_by_diff.values():
        for h in hits:
            h["time"] = tm.seconds(h["tick"])

    parts = {}
    g = named.get("PART GUITAR") or named.get("T1 GEMS")
    if g:
        parts["lead"] = _guitar_track(g, div, tm)
    b = named.get("PART BASS") or named.get("PART RHYTHM")
    if b:
        parts["bass"] = _guitar_track(b, div, tm)
    pro = {}
    for key, names, strings in (("pro_guitar", ("PART REAL_GUITAR", "PART REAL_GUITAR_22"), 6),
                                ("pro_bass", ("PART REAL_BASS", "PART REAL_BASS_22"), 6)):
        track = next((named[n] for n in names if n in named), None)
        if track:
            res = _pro_track(track, tm, strings)
            if res:
                pro[key] = res
    if "PART KEYS" in named:
        five_keys = _guitar_track(named["PART KEYS"], div, tm)
        if five_keys:
            parts["keys_five"] = five_keys
    keys = {}
    for tname, d in _KEY_TRACK.items():
        if tname in named:
            sp = _spans(named[tname])
            notes = [(s, a, e - s if e < 10 ** 11 else 0)
                     for a, lst in sp.items() if 21 <= a <= 108 for s, e in lst]
            if notes:
                keys[d] = key_events(notes, tm)

    lyrics, vocal_notes = [], []
    harmony = {}
    for hname in ("HARM1", "HARM2", "HARM3"):
        if hname in named:
            hn = []
            for a, lst in _spans(named[hname]).items():
                if 36 <= a <= 84:
                    hn += [(tm.seconds(s_), tm.seconds(e_) - tm.seconds(s_), a)
                           for s_, e_ in lst if e_ < 10 ** 11]
            if hn:
                harmony[hname.lower()] = sorted(hn)
    v = named.get("PART VOCALS") or named.get("VOCALS") or named.get("HARM1")
    if v:
        for t, kind, a, b2, *_c in v:
            if kind == "meta" and a in (1, 5):
                txt = _text(b2)
                if txt and not txt.startswith(("[", "(")):
                    lyrics.append((tm.seconds(t), txt))
        for a, lst in _spans(v).items():
            if 36 <= a <= 84:
                for s, e in lst:
                    if e < 10 ** 11:
                        vocal_notes.append((tm.seconds(s), tm.seconds(e) - tm.seconds(s), a))
        # Phrase notes (105 / 106) mark where each sung line ends: add an empty
        # 'line break' marker at each phrase end, which clean_lyrics turns into a line end.
        for a in (105, 106):
            for s_, e_ in _spans(v).get(a, []):
                if e_ < 10 ** 11:
                    lyrics.append((tm.seconds(e_) - 1e-4, ""))
        vocal_notes.sort()
        lyrics.sort(key=lambda x: x[0])
        # the same phrase can be marked twice (105 and 106): keep one break per spot
        dedup = []
        for t, w in lyrics:
            if not w and dedup and not dedup[-1][1] and abs(dedup[-1][0] - t) < 0.01:
                continue
            dedup.append((t, w))
        lyrics = dedup

    sections = []
    for t, kind, a, b2, *_c in named.get("EVENTS", []):
        if kind == "meta" and a in (1, 5):
            txt = _text(b2)
            m = re.match(r"^\[(?:section|prc_)\s*_?(.*)\]$", txt)
            if m and m[1].strip():
                sections.append((tm.seconds(t), m[1].strip().replace("_", " ")))
    drums = drums_by_diff.get(3, [])
    last = max([d["tick"] for hits in drums_by_diff.values() for d in hits] +
               [e["tick"] for p in parts.values() for lst in p.values() for e in lst] +
               [e["tick"] for lst in keys.values() for e in lst] + [0])
    beats, downs = tm.beats(last + 16 * div)    # run four bars past the last note
    return dict(song_meta={}, resolution=div, timemap=tm, beats=beats, downbeats=downs,
                drums=drums, drums_by_diff=drums_by_diff,
                drum_format="five" if five else "pro", parts=parts, keys=keys,
                sections=sections, lyrics=lyrics, vocal_notes=vocal_notes, offset=0.0,
                markers=_markers(named, tm), pro=pro, harmony=harmony)
