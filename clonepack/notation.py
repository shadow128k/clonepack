"""Vocal sheet music (notation_vocals.json) from pitched vocal notes."""
import bisect

_VALUES = [(4.0, 1), (2.0, 2), (1.0, 4), (0.5, 8), (0.25, 16), (0.125, 32)]


def _value(beats_long):
    beats_long = max(beats_long, 0.125)
    return min(_VALUES, key=lambda v: abs(v[0] - beats_long))[1]


def vocal_notation(notes, beats):
    """notes: [(time, length_s, midi)]; beats: [{time, measure}] (measure >= 0 = bar start)."""
    if not notes:
        return None
    bars = [(b["time"], b["measure"], i) for i, b in enumerate(beats) if b["measure"] >= 0]
    starts = [b[0] for b in bars]
    first = min(n[0] for n in notes)
    if not bars or first < bars[0][0]:        # a made-up first bar so early notes have a home
        bars.insert(0, (first, 0, None))
        starts.insert(0, first)
    out, last_ts, by_bar = [], None, {}
    for t, ln, midi in sorted(notes):
        by_bar.setdefault(bisect.bisect_right(starts, t) - 1, []).append((t, ln, midi))
    for bi in sorted(by_bar):
        start, num, bidx = bars[bi]
        if bidx is None:
            n_beats, beat_s = 4, 0.5
            if len(bars) > 1:
                n_beats = 4
                beat_s = max(0.05, (bars[1][0] - start) / 4)
        else:
            nxt = bars[bi + 1][2] if bi + 1 < len(bars) else None
            n_beats = (nxt - bidx) if nxt is not None else 4
            end = beats[nxt]["time"] if nxt is not None else start + 2.0
            beat_s = max(0.05, (end - start) / max(n_beats, 1))
        items = [{"t": round(t, 3), "dur": _value(ln / beat_s), "notes": [{"midi": m}]}
                 for t, ln, m in by_bar[bi]]
        m = {"idx": num, "t": round(start if bidx is not None else first, 3),
             "staves": {"vocal": {"voices": [{"v": 1, "beats": items}]}}}
        if last_ts != n_beats:
            m["ts"] = [n_beats, 4]
            last_ts = n_beats
        out.append(m)
    return {"version": 1, "instrument": "vocals",
            "staves": [{"id": "vocal", "clef": "G2", "label": "Vocals"}], "measures": out}
