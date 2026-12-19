"""Read Clone Hero's song.ini."""


def parse(path):
    """Return the [song] keys as a dict of lower-case key -> text."""
    data = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            continue
    out, in_song = {}, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_song = line.lower() == "[song]"
        elif in_song and "=" in line and not line.startswith(("#", ";")):
            k, v = line.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out
