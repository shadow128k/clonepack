"""Convert song ticks to seconds using a tempo map, and build a beat list."""
import bisect


class TimeMap:
    def __init__(self, resolution, tempos, time_sigs):
        # tempos: [(tick, microseconds_per_quarter)], time_sigs: [(tick, num, den)]
        self.resolution = int(resolution) or 192
        t = sorted({tick: us for tick, us in tempos}.items())
        if not t or t[0][0] != 0:
            t.insert(0, (0, 500000))
        self.tempos = t
        s = sorted({tick: (n, d) for tick, n, d in time_sigs}.items())
        if not s or s[0][0] != 0:
            s.insert(0, (0, (4, 4)))
        # a zero or nonsense time signature in a file is treated as 4/4
        self.sigs = [(tick, n if n > 0 else 4, d if 0 < d <= 64 else 4) for tick, (n, d) in s]
        self._ticks = [tick for tick, _ in t]
        self._secs = []
        sec = 0.0
        for i, (tick, us) in enumerate(t):
            if i:
                ptick, pus = t[i - 1]
                sec += (tick - ptick) * pus / 1e6 / self.resolution
            self._secs.append(sec)

    def seconds(self, tick):
        i = bisect.bisect_right(self._ticks, tick) - 1
        return self._secs[i] + (tick - self._ticks[i]) * self.tempos[i][1] / 1e6 / self.resolution

    def beats(self, last_tick):
        """Beat times (seconds) and a parallel list of 'is downbeat' flags."""
        times, downs = [], []
        for i, (stick, num, den) in enumerate(self.sigs):
            end = self.sigs[i + 1][0] if i + 1 < len(self.sigs) else last_tick + 1
            step = max(1, self.resolution * 4 // den)
            k, tick = 0, stick
            while tick < end:
                times.append(self.seconds(tick))
                downs.append(k % num == 0)
                k += 1
                tick += step
        return times, downs
