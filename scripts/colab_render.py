"""Render a book on a Colab GPU with google-colab-cli, then fetch the job locally.

uv run python scripts/colab_render.py --calibre 4925 --profile george-spanish --chapters 1,7-115
uv run python scripts/colab_render.py book.epub --gpus L4,T4

Tries GPUs fastest first and retries until one is free. The session is always
stopped, and the finished job lands in ~/.kokoro-books/jobs like a local one.
"""

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from kokoro_books.library import calibre
from kokoro_books.studio import HOME

ROOT = Path(__file__).resolve().parent.parent
REMOTE = "/content/kb"


def colab(*args, input=None, check=True):
    p = subprocess.run(["colab", *args], input=input, capture_output=True, text=True)
    if check and p.returncode:
        raise RuntimeError(f"colab {' '.join(args)} failed:\n{p.stdout}{p.stderr}")
    return p


def remote(session, code):
    """Run Python in the remote kernel and return its printed output."""
    return colab("exec", "-s", session, "--timeout", "0", input=code).stdout


def acquire(session, gpus, max_wait, pause):
    deadline = time.monotonic() + max_wait
    while True:
        for gpu in gpus:
            try:
                # Some accelerators queue silently instead of refusing.
                subprocess.run(["colab", "new", "-s", session, "--gpu", gpu],
                               capture_output=True, timeout=120)
            except subprocess.TimeoutExpired:
                colab("stop", "-s", session, check=False)
            if colab("status", "-s", session, check=False).returncode == 0:
                print(f"Got {gpu} as session {session}", flush=True)
                return gpu
            print(f"{gpu} unavailable", flush=True)
        if time.monotonic() + pause > deadline:
            raise RuntimeError(f"No GPU from {gpus} within {max_wait}s")
        print(f"Retrying in {pause}s", flush=True)
        time.sleep(pause)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file", nargs="?", type=Path)
    p.add_argument("--calibre", type=int, help="Calibre book ID instead of a file")
    p.add_argument("--library", type=Path, default=Path.home() / "Calibre Library")
    p.add_argument("--profile", default="heart", help="stock name or local .toml")
    p.add_argument("--chapters")
    p.add_argument("--omit-notes", action="store_true")
    p.add_argument("--bitrate", type=int, default=64)
    p.add_argument("--gpus", default="H100,G4,A100,L4,T4",
                   help="preference order, fastest first")
    p.add_argument("--max-wait", type=int, default=3600, help="seconds to wait for a GPU")
    p.add_argument("--retry", type=int, default=60, help="seconds between GPU rounds")
    p.add_argument("--poll", type=int, default=60, help="seconds between progress checks")
    p.add_argument("--session", default="kokoro-render")
    a = p.parse_args()
    if bool(a.file) == bool(a.calibre):
        p.error("Give a file or --calibre ID")
    book = a.file or calibre(a.library, "convert", str(a.calibre))

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["uv", "build", "--wheel", "-q", "-o", tmp], cwd=ROOT, check=True)
        wheel = next(Path(tmp).glob("*.whl"))
        acquire(a.session, a.gpus.split(","), a.max_wait, a.retry)
        try:
            remote(a.session, f"import os; os.makedirs({REMOTE!r}, exist_ok=True)")
            uploads = [book, wheel]
            profile = a.profile
            if profile.endswith(".toml"):
                uploads.append(Path(profile))
                profile = f"{REMOTE}/{Path(profile).name}"
            for f in uploads:
                colab("upload", "-s", a.session, str(f), f"{REMOTE}/{f.name}")
            print("Installing", flush=True)
            print(remote(a.session, f"""
import subprocess
for c in ["pip install -q {REMOTE}/{wheel.name}",
          "pip uninstall -y -q onnxruntime && pip install -q onnxruntime-gpu",
          "kokoro-books setup"]:
    r = subprocess.run(c, shell=True, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(c + "\\n" + r.stdout + r.stderr)
print(subprocess.run("nvidia-smi --query-gpu=name --format=csv,noheader",
                     shell=True, capture_output=True, text=True).stdout)
""").strip(), flush=True)

            cmd = ["kokoro-books", "convert", f"{REMOTE}/{book.name}", "--profile", profile,
                   "--bitrate", str(a.bitrate)]
            if a.chapters:
                cmd += ["--chapters", a.chapters]
            if a.omit_notes:
                cmd.append("--omit-notes")
            # Detached so a dropped CLI connection cannot kill the render.
            shell = f"{shlex.join(cmd)} > {REMOTE}/render.log 2>&1; echo $? > {REMOTE}/render.rc"
            remote(a.session, f"""
import os, subprocess
for f in ("render.rc", "render.log"):
    if os.path.exists("{REMOTE}/" + f): os.remove("{REMOTE}/" + f)
subprocess.Popen(["bash", "-c", {shell!r}], start_new_session=True,
                 env=dict(os.environ, ONNX_PROVIDER="CUDAExecutionProvider"))
""")
            status = f"""
import os, json
log = open("{REMOTE}/render.log", errors="replace").read() if os.path.exists("{REMOTE}/render.log") else ""
lines = [l for l in log.replace("\\r", "\\n").splitlines() if l.strip()]
rc = open("{REMOTE}/render.rc").read().strip() if os.path.exists("{REMOTE}/render.rc") else None
print(json.dumps(dict(rc=rc, first=lines[:1], last=lines[-3:])))
"""
            while True:
                time.sleep(a.poll)
                s = json.loads(remote(a.session, status).strip().splitlines()[-1])
                print(time.strftime("%H:%M"), s["last"][-1] if s["last"] else "starting", flush=True)
                if s["rc"] is not None:
                    break
            if s["rc"] != "0":
                raise RuntimeError("Remote render failed:\n" + "\n".join(s["last"]))
            folder = s["first"][0].strip()
            local = HOME / "jobs" / Path(folder).name
            local.mkdir(parents=True, exist_ok=False)
            for name in ("book.m4b", "manifest.json", "quality.json", "chapters.ffmeta"):
                colab("download", "-s", a.session, f"{folder}/{name}", str(local / name))
            print(f"Downloaded {local}", flush=True)
        finally:
            colab("stop", "-s", a.session, check=False)
            print("Session stopped", flush=True)
    subprocess.run(["kokoro-books", "verify", str(local / "book.m4b")], check=True,
                   stdout=subprocess.DEVNULL)
    print(local / "book.m4b")


if __name__ == "__main__":
    sys.exit(main())
