"""Read a FeedPak (zip) and add Expert drums to it."""
import json
import zipfile
import yaml

# (lane, cymbal) for Pro drums, lane for five-lane  ->  (kit id, drums s/f, score s/f/mt)
_KIT = {
    "kick":      ("kick",      (1, 12), (0, 13, False)),
    "snare":     ("snare",     (1, 14), (1, 15, False)),
    "tom_hi":    ("tom_hi",    (2, 0),  (4, 5, False)),
    "tom_mid":   ("tom_mid",   (1, 21), (3, 7, False)),
    "tom_floor": ("tom_floor", (1, 17), (2, 7, False)),
    "hh_closed": ("hh_closed", (1, 18), (4, 8, True)),
    "ride":      ("ride",      (2, 3),  (3, 10, True)),
    "crash_l":   ("crash_l",   (2, 1),  (5, 5, True)),
}
_NAMES = {"kick": "Kick", "snare": "Snare", "tom_hi": "Tom 1 (hi)", "tom_mid": "Tom 2 (mid)",
          "tom_floor": "Tom 4 (floor)", "hh_closed": "Hi-hat (closed)",
          "crash_l": "Crash (left)", "ride": "Ride"}
_ORDER = ["kick", "snare", "tom_hi", "tom_mid", "tom_floor", "hh_closed", "crash_l", "ride"]
# Order of simultaneous hits (kick first, then snare, hats, toms, ride, crash).
_ORDER_KICKFIRST = ["kick", "snare", "hh_closed", "tom_hi", "tom_mid", "ride", "tom_floor", "crash_l"]

_PRO = {("red", False): "snare", ("red", True): "snare",
        ("yellow", True): "hh_closed", ("yellow", False): "tom_hi",
        ("blue", True): "ride", ("blue", False): "tom_mid",
        ("green", True): "crash_l", ("green", False): "tom_floor",
        ("orange", True): "crash_l", ("orange", False): "crash_l"}
_FIVE = {"red": "snare", "yellow": "hh_closed", "blue": "tom_mid",
         "green": "tom_floor", "orange": "crash_l"}


def pad_for(hit, drum_format):
    """Kit pad id for one parsed drum hit."""
    if hit["lane"] == "kick":
        return "kick"
    if drum_format == "five":
        return _FIVE[hit["lane"]]
    return _PRO[(hit["lane"], hit["cymbal"])]


def _note(t, sf, mt=False):
    return {"t": round(t, 3), "s": sf[0], "f": sf[1], "sus": 0.0, "sl": -1, "slu": -1,
            "bn": 0.0, "ho": False, "po": False, "hm": False, "hp": False, "pm": False,
            "mt": mt, "vb": False, "tr": False, "ac": False, "tp": False}


def build_drums(hits, beats, anchor_time=None):
    """hits: [(time_seconds, pad_id)] already in Rocksmith time. Returns the three payloads."""
    seen, hits2 = set(), []
    for t, pad in sorted(hits, key=lambda h: (round(h[0], 3), _ORDER_KICKFIRST.index(h[1]))):
        key = (round(t, 3), pad)
        if key not in seen:
            seen.add(key)
            hits2.append(key)
    drums_notes = [_note(t, _KIT[p][1]) for t, p in hits2]
    score_notes = [_note(t, _KIT[p][2][:2], _KIT[p][2][2]) for t, p in hits2]
    first = anchor_time if anchor_time is not None else (hits2[0][0] if hits2 else 0.0)

    def arr(name, notes, anchors):
        return {"name": name, "tuning": [0] * 6, "capo": 0, "notes": notes, "chords": [],
                "anchors": anchors, "handshapes": [], "templates": [],
                "phrases": None, "beats": beats}
    used = [p for p in _ORDER if any(p == q for _, q in hits2)]
    tab = {"version": 1, "name": "Drums",
           "kit": [{"id": p, "name": _NAMES[p]} for p in used],
           "hits": [{"t": t, "p": p} for t, p in hits2]}
    return (arr("drums", drums_notes, [{"time": round(first, 3), "fret": 0, "width": 25}]),
            arr("drums_score", score_notes, []), tab)


def add_drums(src, dst, hits, anchor_time=None):
    """Copy FeedPak src to dst with drums added. hits = [(rs_time, pad_id)]."""
    with zipfile.ZipFile(src) as zin:
        files = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    manifest = yaml.safe_load(files["manifest.yaml"])
    timeline = json.loads(files["song_timeline.json"])
    drums, score, tab = build_drums(hits, timeline["beats"], anchor_time)
    have = {a["id"] for a in manifest.get("arrangements", [])}
    for aid, name, typ, payload in (("drums", "Drums", "drums", drums),
                                    ("drums_score", "Drums Score", "drums_score", score)):
        if aid in have:        # existing Rocksmith arrangements win on a name clash
            continue
        manifest["arrangements"].append({"id": aid, "name": name,
                                         "file": f"arrangements/{aid}.json",
                                         "tuning": [0] * 6, "capo": 0, "type": typ})
        files[f"arrangements/{aid}.json"] = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")).encode()
    manifest["drum_tab"] = "drum_tab_drums.json"
    files["drum_tab_drums.json"] = json.dumps(
        tab, ensure_ascii=False, separators=(",", ":")).encode()
    files["manifest.yaml"] = yaml.safe_dump(manifest, sort_keys=False,
                                            allow_unicode=True).encode()
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, data in files.items():
            zout.writestr(name, data)
    return dst
