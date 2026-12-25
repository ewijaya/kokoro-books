"""Upload a finished audiobook and its cover to Google Drive with rclone.

python3 scripts/drive_share.py 3b653bde1ce0            # private copy in Drive
python3 scripts/drive_share.py 3b653bde1ce0 --share    # plus link and WhatsApp text

Files go to <remote>:Audiobooks/<Title> - <Author>/. The cover is the art
embedded in the M4B. --share makes the M4B viewable by anyone with the link,
so use it only for books you have the right to distribute. With
~/.config/kokoro-books/links.json set up, the message carries a tracked
link (scripts/links.py) instead of the raw Drive URL.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import links

HOME = Path(os.environ.get("KOKORO_BOOKS_HOME", Path.home() / ".kokoro-books"))


def rclone(*args):
    # stderr passes through so progress and errors stay visible.
    return subprocess.run(["rclone", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def main():
    p = argparse.ArgumentParser()
    p.add_argument("job", help="job ID or path to an .m4b")
    p.add_argument("--share", action="store_true", help="create an anyone-with-link URL")
    p.add_argument("--no-track", action="store_true",
                   help="use the raw Drive link even if links.json is set up")
    p.add_argument("--alias", help="tinyurl.com/<alias> for the tracked link")
    p.add_argument("--remote", default="gdrive")
    p.add_argument("--folder", default="Audiobooks")
    a = p.parse_args()

    src = Path(a.job)
    if not src.suffix:
        folder = HOME / "jobs" / a.job
        src = folder / "book-cover.m4b"
        if not src.exists():
            src = folder / "book.m4b"
    folder = src.parent
    j = json.loads((folder / "manifest.json").read_bytes())
    q = json.loads((folder / "quality.json").read_bytes())
    title = j["meta"].get("title") or "Untitled"
    author = j["meta"].get("creator") or "Unknown"
    author = re.sub(r"^([^,]+),\s*([^,]+)$", r"\2 \1", author)  # "Urbano, Pilar"
    name = re.sub(r'[\\/:*?"<>|]', "", f"{title} - {author}").strip()
    dest = f"{a.remote}:{a.folder}/{name}"

    cover = folder / "share-cover.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v",
                    "-frames:v", "1", "-c", "copy", str(cover)], check=True)
    print(f"Uploading to {dest}/", flush=True)
    rclone("copyto", str(src), f"{dest}/{name}.m4b", "--drive-chunk-size", "64M",
           "-v", "--stats", "30s", "--stats-one-line")
    rclone("copyto", str(cover), f"{dest}/{name}.jpg")
    print("Uploaded", flush=True)
    if not a.share:
        return

    link = rclone("link", f"{dest}/{name}.m4b").strip()
    if links.configured() and not a.no_track:
        link = links.add(links.slugify(title), link, f"{title} — {author}")
        link = links.shorten(link, a.alias or links.alias(title)) or link
        print(f"Tracked link {link} (counts: python3 scripts/links.py stats)", flush=True)
    hours, rest = divmod(round(q["duration"] / 60), 60)
    size = src.stat().st_size / 1e6
    msg = (
        f"🎧 *{title}* — {author}\n"
        f"Audiobook · {hours} h {rest:02d} min · {len(q['chapters'])} chapters\n\n"
        f"Download ({size:.0f} MB, M4B): {link}\n\n"
        "Open it in an audiobook app to keep chapters and your place: "
        "BookPlayer (iPhone) or Smart AudioBook Player (Android)."
    )
    (folder / "whatsapp.txt").write_text(msg + "\n")
    print(f"\nCover to attach: {cover}\nMessage saved to {folder / 'whatsapp.txt'}\n\n{msg}")


if __name__ == "__main__":
    sys.exit(main())
