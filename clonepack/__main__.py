"""Command line: python -m clonepack <song folder> [output.feedpak] [--ffmpeg PATH]"""
import argparse
import os
import sys

from . import ch2fp


def main(argv=None):
    ap = argparse.ArgumentParser(prog="clonepack",
                                 description="Convert a Clone Hero song folder to a FeedPak.")
    ap.add_argument("folder", help="a Clone Hero song folder, or a folder of many songs")
    ap.add_argument("output", nargs="?", help="output .feedpak (one song) or output folder (many songs)")
    ap.add_argument("--ffmpeg", help="path to ffmpeg (needed unless the audio is already .ogg)")
    ap.add_argument("--five-fret", action="store_true",
                    help="also copy the ordinary five-fret guitar/bass/rhythm notes (off by default)")
    ap.add_argument("--five-lane-keys", action="store_true",
                    help="also copy the simplified 5-lane keys part (off by default)")
    ap.add_argument("--overwrite", action="store_true", help="folder mode: redo songs already converted")
    ap.add_argument("--limit", type=int, help="folder mode: stop after this many songs")
    a = ap.parse_args(argv)
    opts = dict(ffmpeg=a.ffmpeg, include_five_fret=a.five_fret,
                include_five_lane_keys=a.five_lane_keys)
    is_song = any(f.lower() in ("notes.mid", "notes.chart") for f in os.listdir(a.folder))
    if is_song:
        out = a.output or os.path.basename(os.path.normpath(a.folder)) + ".feedpak"
        try:
            ch2fp.convert(a.folder, out, **opts)
        except ch2fp.NothingToPlay as exc:
            print("Skipped:", exc)
            return 1
        print("Wrote", out)
    else:                                    # a library: convert every song inside
        from .library import convert_library
        out_dir = a.output or "clonepack-output"
        convert_library(a.folder, out_dir, overwrite=a.overwrite, limit=a.limit, **opts)


if __name__ == "__main__":
    sys.exit(main())
