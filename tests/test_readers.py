import os, struct, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from clonepack import chart, mid, ini

def test_chart():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "notes.chart")
    open(p, "w").write('''[Song]
{
  Name = "T"
  Resolution = 192
}
[SyncTrack]
{
  0 = TS 4
  0 = B 120000
  768 = B 60000
}
[ExpertDrums]
{
  0 = N 0 0
  192 = N 2 0
  192 = N 66 0
  768 = N 3 0
  960 = N 32 0
}
''')
    r = chart.parse(p)
    assert r["drum_format"] == "pro" and r["song_meta"]["Name"] == "T"
    t = [round(x["time"], 3) for x in r["drums"]]
    assert t == [0.0, 0.5, 2.0, 3.0], t       # 120 bpm then 60 bpm at beat 4
    assert r["drums"][1]["cymbal"] and not r["drums"][2]["cymbal"]
    assert r["drums"][3]["double_kick"]
    assert round(r["beats"][4], 3) == 2.0

def _trk(evs):
    out, last = b"", 0
    for t, data in evs:
        d = t - last; last = t
        v = [d & 0x7F]; d >>= 7
        while d: v.insert(0, (d & 0x7F) | 0x80); d >>= 7
        out += bytes(v) + data
    out += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(out)) + out

def test_mid():
    d = tempfile.mkdtemp(); p = os.path.join(d, "notes.mid")
    tempo = b"\xff\x51\x03" + (500000).to_bytes(3, "big")
    name = b"\xff\x03\x0aPART DRUMS"
    ev = [(0, name), (0, b"\x90\x60\x64"), (480, b"\x90\x62\x64"), (960, b"\x90\x6e\x64"),
          (960, b"\x90\x62\x64"), (1000, b"\x80\x6e\x40")]
    data = b"MThd" + struct.pack(">IHHH", 6, 1, 2, 480) + _trk([(0, tempo)]) + _trk(ev)
    open(p, "wb").write(data)
    r = mid.parse(p)
    assert [round(x["time"], 3) for x in r["drums"]] == [0.0, 0.5, 1.0]
    assert [x["cymbal"] for x in r["drums"]] == [False, True, False]  # 3rd is under tom marker

def test_ini():
    d = tempfile.mkdtemp(); p = os.path.join(d, "song.ini")
    open(p, "w", encoding="utf-8").write("[song]\nname = A\nArtist = B\n")
    assert ini.parse(p) == {"name": "A", "artist": "B"}



def test_slide_format():
    from clonepack.ch2fp import link_slide, unpitched_slide
    a = {"t": 248.849, "s": 1, "f": 1}
    b = {"t": 249.127, "s": 1, "f": 13, "sus": 0.139}
    assert link_slide(a, b) == {"t": 248.849, "s": 1, "f": 1, "sus": 0.278, "sl": 13, "ln": True}
    assert unpitched_slide({"t": 249.682, "s": 1, "f": 13}, 8, 0.278) == \
        {"t": 249.682, "s": 1, "f": 13, "sus": 0.278, "slu": 8}


for f in (test_chart, test_mid, test_ini, test_slide_format):
    f(); print("ok", f.__name__)
