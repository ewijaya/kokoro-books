#!/usr/bin/env python3
"""Helpers for audiobook covers: Calibre source, retail finishing, M4B embedding."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("KOKORO_BOOKS_HOME", Path.home() / ".kokoro-books"))


def dims(path: Path) -> tuple[int, int]:
    out = subprocess.check_output(
        ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], text=True
    )
    vals = [int(line.split()[-1]) for line in out.splitlines()[1:]]
    return vals[0], vals[1]


def source(a):
    root = a.library.expanduser().resolve()
    db = root / "metadata.db"
    if not db.is_file():
        sys.exit("No Calibre metadata.db under --library")
    with sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True) as con:
        row = con.execute(
            "SELECT title, path, has_cover, pubdate, series_index FROM books WHERE id=?",
            (a.id,),
        ).fetchone()
        if not row:
            sys.exit(f"No Calibre book with ID {a.id}")
        title, folder, has_cover, pubdate, series_index = row

        def names(table, link, col):
            return [
                r[0]
                for r in con.execute(
                    f"SELECT {table}.name FROM {table} JOIN {link} ON {table}.id={link}.{col} "
                    f"WHERE {link}.book=? ORDER BY {link}.id",
                    (a.id,),
                )
            ]

        authors = [n.replace("|", ",") for n in names("authors", "books_authors_link", "author")]
        series = names("series", "books_series_link", "series")
        publisher = names("publishers", "books_publishers_link", "publisher")
    cover = (root / folder / "cover.jpg").resolve()
    if not (has_cover and root in cover.parents and cover.is_file()):
        sys.exit("This Calibre book has no cover.jpg")
    work = HOME / "covers" / str(a.id)
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cover, work / "source.jpg")
    w, h = dims(work / "source.jpg")
    meta = dict(
        id=a.id,
        title=title,
        authors=authors,
        series=series[0] if series else None,
        series_index=series_index if series else None,
        publisher=publisher[0] if publisher else None,
        year=(pubdate or "")[:4] or None,
        source=str(work / "source.jpg"),
        source_size=[w, h],
        work=str(work),
    )
    (work / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(json.dumps(meta, indent=2, ensure_ascii=False))


def finalize(a):
    w, h = dims(a.raw)
    side = min(w, h)
    tmp = a.out.with_suffix(".tmp.png")
    shutil.copyfile(a.raw, tmp)
    if w != h:
        # Centre crop only trims a near-square render; reject anything else.
        if max(w, h) / side > 1.05:
            tmp.unlink()
            sys.exit(f"Render is {w}x{h}, not square; regenerate at 1:1")
        subprocess.run(
            ["sips", "-c", str(side), str(side), str(tmp)], check=True, capture_output=True
        )
    subprocess.run(
        [
            "sips",
            "-z", str(a.size), str(a.size),
            "-m", "/System/Library/ColorSync/Profiles/sRGB Profile.icc",
            "-s", "format", "jpeg",
            "-s", "formatOptions", "92",
            "-s", "dpiWidth", "72",
            "-s", "dpiHeight", "72",
            str(tmp),
            "--out", str(a.out),
        ],
        check=True,
        capture_output=True,
    )
    tmp.unlink()
    thumb = a.out.with_name(a.out.stem + "-thumb.jpg")
    subprocess.run(
        ["sips", "-Z", "240", str(a.out), "--out", str(thumb)],
        check=True,
        capture_output=True,
    )
    print(json.dumps(dict(cover=str(a.out), size=dims(a.out), native=[w, h],
                          upscaled=side < a.size, thumb=str(thumb)), indent=2))


def label(a):
    from PIL import Image, ImageDraw, ImageFont

    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4)) + (255,)

    im = Image.open(a.cover).convert("RGB")
    W, H = im.size
    band, d = round(W * a.thickness), round(W * a.inset)
    # Strip long enough to run off both edges of the corner.
    L = round(d * 2 ** 0.5) + band * 2
    strip = Image.new("RGBA", (L, band), rgb(a.bg))
    font = ImageFont.truetype(
        "/System/Library/Fonts/Avenir Next.ttc", round(band * 0.52), index=2
    )  # Demi Bold
    g = ImageDraw.Draw(strip)
    track = round(band * 0.16)
    widths = [g.textlength(c, font=font) for c in a.text]
    x = (L - (sum(widths) + track * (len(a.text) - 1))) / 2
    for c, w in zip(a.text, widths):
        g.text((x, band / 2), c, font=font, fill=rgb(a.fg), anchor="lm")
        x += w + track
    # "/" corners read upwards, "\" corners read downwards.
    rot = strip.rotate(45 if a.corner in ("br", "tl") else -45,
                       resample=Image.BICUBIC, expand=True)
    cx = W - d / 2 if a.corner[1] == "r" else d / 2
    cy = H - d / 2 if a.corner[0] == "b" else d / 2
    im.paste(rot, (round(cx - rot.width / 2), round(cy - rot.height / 2)), rot)
    im.save(a.out, "JPEG", quality=92, dpi=(72, 72))
    print(json.dumps(dict(cover=str(a.out), corner=a.corner, size=[W, H])))


def embed(a):
    out = a.out or a.m4b.with_name(a.m4b.stem + "-cover.m4b")
    if out.resolve() == a.m4b.resolve():
        sys.exit("Choose an output path different from the input")
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-i", str(a.m4b), "-i", str(a.cover),
            "-map", "0:a", "-map", "1:v",
            "-map_metadata", "0", "-map_chapters", "0",
            "-c", "copy", "-disposition:v:0", "attached_pic",
            "-movflags", "+faststart",
            str(out),
        ],
        check=True,
    )
    streams = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_chapters",
             "-of", "json", str(out)]
        )
    )
    pics = [s for s in streams["streams"] if s.get("disposition", {}).get("attached_pic")]
    if len(pics) != 1:
        sys.exit("Embedded cover missing from output")
    print(json.dumps(dict(file=str(out), cover=f"{pics[0]['width']}x{pics[0]['height']}",
                          chapters=len(streams["chapters"])), indent=2))


def main():
    p = argparse.ArgumentParser(prog="cover.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("source", help="Copy a Calibre cover and metadata to a work dir")
    s.add_argument("id", type=int)
    s.add_argument("--library", type=Path, default=Path.home() / "Calibre Library")
    f = sub.add_parser("finalize", help="Square sRGB 72 dpi JPEG at retail size")
    f.add_argument("raw", type=Path)
    f.add_argument("out", type=Path)
    f.add_argument("--size", type=int, default=2400)
    lb = sub.add_parser("label", help="Overlay a thin diagonal corner sash (needs Pillow)")
    lb.add_argument("cover", type=Path)
    lb.add_argument("out", type=Path)
    lb.add_argument("--corner", choices=["br", "bl", "tr", "tl"], required=True)
    lb.add_argument("--bg", default="#FFFFFF", help="sash colour, hex")
    lb.add_argument("--fg", default="#111111", help="text colour, hex")
    lb.add_argument("--text", default="AUDIOBOOK")
    lb.add_argument("--thickness", type=float, default=0.042, help="fraction of width")
    lb.add_argument("--inset", type=float, default=0.235, help="fraction of width")
    e = sub.add_parser("embed", help="Replace the cover of an M4B without re-encoding")
    e.add_argument("m4b", type=Path)
    e.add_argument("cover", type=Path)
    e.add_argument("--out", type=Path)
    a = p.parse_args()
    {"source": source, "finalize": finalize, "label": label, "embed": embed}[a.cmd](a)


if __name__ == "__main__":
    main()
