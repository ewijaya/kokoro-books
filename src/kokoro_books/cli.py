import argparse
import json
import platform
import shutil
import sys
import urllib.request
import uuid
from pathlib import Path

from .audio import package, verify
from .books import clean, load, selection
from .library import calibre
from .profiles import available, profile
from .studio import FILES, HOME, MODELS, PROFILES, digest, models, plan, render, save


def setup():
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        file = MODELS / name
        if file.exists() and digest(file) == sha:
            continue
        tmp = MODELS / (uuid.uuid4().hex + ".part")
        try:
            with (
                urllib.request.urlopen(
                    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
                    + name,
                    timeout=60,
                ) as src,
                tmp.open("wb") as out,
            ):
                shutil.copyfileobj(src, out)
            if digest(tmp) != sha:
                raise ValueError(f"Checksum mismatch for {name}")
            tmp.replace(file)
        finally:
            tmp.unlink(missing_ok=True)
    print(models())


def run():
    parser = argparse.ArgumentParser(prog="kokoro-books")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("setup", "doctor", "profiles", "voices", "status"):
        sub.add_parser(name)
    sub.add_parser("verify").add_argument("file", type=Path)
    resume = sub.add_parser("resume")
    resume.add_argument("id")
    resume.add_argument("--chapter", type=int, default=0)
    resume.add_argument("--segment", type=int, default=0)
    for name in ("inspect", "convert", "preview", "calibre", "batch"):
        p = sub.add_parser(name)
        if name == "calibre":
            p.add_argument(
                "action", choices=["list", "search", "inspect", "convert", "preview"]
            )
            p.add_argument("value", nargs="?")
            p.add_argument(
                "--library", type=Path, default=Path.home() / "Calibre Library"
            )
        else:
            p.add_argument("files", nargs="+" if name == "batch" else 1, type=Path)
        p.add_argument("--profile", default="heart")
        p.add_argument("--chapters")
        p.add_argument("--pages")
        p.add_argument("--text", action="store_true")
        p.add_argument("--omit-notes", action="store_true")
        p.add_argument("--bitrate", type=int, choices=[48, 64, 80, 96, 128], default=64)
    a = parser.parse_args()
    cmd = a.cmd
    if cmd == "setup":
        return setup()
    if cmd == "doctor":
        print(platform.machine(), sys.version, HOME)
        for exe in ("ffmpeg", "ffprobe"):
            if not shutil.which(exe):
                raise ValueError(f"Install {exe} on PATH")
            print(shutil.which(exe))
        print(models())
        return
    if cmd == "profiles":
        for f in sorted(PROFILES.glob("*.toml")):
            p = profile(f.stem)
            print(p["id"], p["description"], p["voices"])
        return
    if cmd == "voices":
        models()
        print(*available())
        return
    if cmd == "status":
        for f in sorted((HOME / "jobs").glob("*/manifest.json")):
            j = json.loads(f.read_bytes())
            if j["state"] == "rendering" and (f.parent / "progress").exists():
                j["done"] = int((f.parent / "progress").read_bytes())
            print(f.parent.name, j["state"], j["done"], j["meta"].get("title"))
        return
    if cmd == "verify":
        sibling = a.file.with_name("manifest.json")
        expected = (
            json.loads(sibling.read_bytes())
            if a.file.name == "book.m4b" and sibling.exists()
            else None
        )
        print(json.dumps(verify(a.file.resolve(), expected), indent=2))
        return
    if cmd == "resume":
        if len(a.id) != 12 or not a.id.isalnum():
            raise ValueError("Invalid job ID")
        folder = HOME / "jobs" / a.id
        j = json.loads((folder / "manifest.json").read_bytes())
        if not 0 <= a.segment <= sum(len(c["parts"]) for c in j["chapters"]):
            raise ValueError("Segment out of range")
        if not 0 <= a.chapter <= len(j["chapters"]):
            raise ValueError("Chapter out of range")
        render(folder, j, a.segment, a.chapter)
        package(folder, j)
        return
    if cmd == "calibre":
        if a.action != "list" and not a.value:
            parser.error("Provide an ID or search term")
        file = calibre(a.library, a.action, a.value)
        if not file:
            return
        cmd = a.action
        a.files = [file]
    for path in a.files:
        meta, chapters, cover = load(path, a.pages, not a.omit_notes)
        if not chapters:
            raise ValueError("No readable chapters")
        indices = selection(a.chapters, len(chapters))
        if cmd == "inspect":
            print(meta)
            for i in indices:
                title, lines = chapters[i]
                print(
                    i + 1,
                    title,
                    len(lines),
                    "paragraphs",
                    len(" ".join(lines).split()),
                    "words",
                )
                if a.text:
                    print("\n\n".join(map(clean, lines)))
            continue
        p = profile(a.profile)
        models()
        if set(p["voices"]) - set(available()):
            raise ValueError("Unknown voice. See voices")
        folder = plan(
            (meta, [chapters[i] for i in indices], cover), p, cmd == "preview"
        )
        j = json.loads((folder / "manifest.json").read_bytes())
        j["bitrate"] = a.bitrate
        save(folder, j)
        render(folder, j)
        package(folder, j)


def main():
    try:
        run()
    except KeyboardInterrupt:
        sys.exit("Interrupted. Use status and resume JOB_ID.")
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
