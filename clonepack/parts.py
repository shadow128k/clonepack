"""Shared helpers that turn raw note lists into playable events."""

DIFFS = {"Easy": 0, "Medium": 1, "Hard": 2, "Expert": 3}
OPEN = 5  # lane id used for the open note


def guitar_events(notes, forced_hopo, forced_strum, taps, res, tm):
    """notes: [(tick, lane, length_ticks)] with lane 0-4 or OPEN.
    forced_*/taps: callables tick -> bool."""
    by_tick = {}
    for tick, lane, ln in notes:
        e = by_tick.setdefault(tick, {"lanes": set(), "len": 0})
        e["lanes"].add(lane)
        e["len"] = max(e["len"], ln)
    thr = (65 * res) // 192
    out, prev = [], None
    for tick in sorted(by_tick):
        lanes = sorted(by_tick[tick]["lanes"])
        auto = (prev is not None and tick - prev["tick"] <= thr and len(lanes) == 1
                and lanes != prev["lanes"])
        tap = taps(tick)
        strum = forced_strum(tick)
        hopo = tap or forced_hopo(tick) or (auto and not strum)
        t = tm.seconds(tick)
        sus = tm.seconds(tick + by_tick[tick]["len"]) - t if by_tick[tick]["len"] else 0.0
        ev = {"tick": tick, "time": t, "lanes": lanes, "sus": sus, "hopo": bool(hopo),
              "tap": bool(tap)}
        out.append(ev)
        prev = ev
    return out


def key_events(notes, tm):
    return [{"tick": t, "time": tm.seconds(t), "pitch": p,
             "sus": tm.seconds(t + ln) - tm.seconds(t) if ln else 0.0}
            for t, p, ln in sorted(notes)]
