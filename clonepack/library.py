"""Convert a whole folder of Clone Hero songs."""
import os
import re
import traceback

from . import ch2fp, ini as ini_reader


def find_song_folders(root):
    for d, sub, files in os.walk(root):
        low = {f.lower() for f in files}
        if "notes.mid" in low or "notes.chart" in low:
            sub[:] = []
            yield d


def _safe(name):
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .") or "song"


def _label(folder):
    ini_path = next((os.path.join(folder, f) for f in os.listdir(folder)
                     if f.lower() == "song.ini"), None)
    info = ini_reader.parse(ini_path) if ini_path else {}
    from .ch2fp import strip_tags
    artist, title = strip_tags(info.get("artist", "")).strip(), strip_tags(info.get("name") or "").strip()
    return _safe(f"{artist} - {title}" if artist and title else os.path.basename(folder))


def convert_library(root, out_dir, overwrite=False, limit=None, log=print, **options):
    os.makedirs(out_dir, exist_ok=True)
    done, skipped, failed, nothing = 0, 0, [], 0
    used = set()
    for n, folder in enumerate(find_song_folders(root)):
        if limit is not None and done + len(failed) + nothing >= limit:
            break
        label = _label(folder)
        out = os.path.join(out_dir, label + ".feedpak")
        k = 2
        while out in used:                      # two songs with the same name
            out = os.path.join(out_dir, f"{label} ({k}).feedpak")
            k += 1
        used.add(out)
        if os.path.exists(out) and not overwrite:
            skipped += 1
            continue
        log(f"[{n + 1}] {label}")
        try:
            ch2fp.convert(folder, out, log=lambda *a: None, **options)
            done += 1
        except ch2fp.NothingToPlay as exc:
            nothing += 1
            log(f"   skipped: {exc}")
            try:
                if os.path.exists(out):
                    os.remove(out)
            except OSError:
                pass
        except Exception as exc:
            failed.append((folder, str(exc)))
            log(f"   FAILED: {exc}")
            try:
                if os.path.exists(out):
                    os.remove(out)
            except OSError:
                pass
    log(f"Done: {done} converted, {skipped} already there, {nothing} skipped (nothing to play), "
        f"{len(failed)} failed.")
    return done, skipped, failed
