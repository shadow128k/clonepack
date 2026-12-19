"""Command line: python -m clonepack <song folder> [output.feedpak] [--ffmpeg PATH]"""
import argparse
import os
import sys

from . import ch2fp


def main(argv=None):
    ap = argparse.ArgumentParser(prog="clonepack",
                                 description="Convert a Clone Hero song folder to a FeedPak.")
    ap.add_argument("folder", help="Clone Hero song folder (has notes.mid or notes.chart)")
    ap.add_argument("output", nargs="?", help="output .feedpak (default: next to the folder name)")
    ap.add_argument("--ffmpeg", help="path to ffmpeg (needed unless the audio is already .ogg)")
    ap.add_argument("--five-fret", action="store_true",
                    help="also copy the ordinary five-fret guitar/bass/rhythm notes (off by default)")
    a = ap.parse_args(argv)
    out = a.output or os.path.basename(os.path.normpath(a.folder)) + ".feedpak"
    ch2fp.convert(a.folder, out, ffmpeg=a.ffmpeg, include_five_fret=a.five_fret)
    print("Wrote", out)


if __name__ == "__main__":
    sys.exit(main())
