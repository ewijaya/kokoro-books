import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path

import numpy as np

from .books import clean

HOME = Path(os.getenv("KOKORO_BOOKS_HOME", "~/.kokoro-books")).expanduser()
MODELS = Path(os.getenv("KOKORO_MODELS", HOME / "models")).expanduser()
FILES = {
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
PROFILES = Path(__file__).parent / "profiles"


def digest(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def models():
    paths = []
    for n, h in FILES.items():
        file = MODELS / n
        if not file.exists() or digest(file) != h:
            raise ValueError(f"Missing or incorrect {file}. Run kokoro-books setup")
        paths.append(str(file))
    return paths


def atomic(file: Path, data: bytes):
    tmp = file.with_name(uuid.uuid4().hex + ".part")
    tmp.write_bytes(data)
    tmp.replace(file)


def save(folder, j):
    atomic(
        folder / "manifest.json", json.dumps(j, ensure_ascii=False, indent=1).encode()
    )


def chunks(s: str):
    while len(s) > 220:
        cuts = [
            m.start()
            for m in re.finditer(r"(?<=[.!?;:,]) ", s[:221])
            if not re.search(r"\b(?:Mr|Mrs|Ms|Dr|Prof|St|[A-Z])\.$", s[: m.start()])
        ]
        cut = max(cuts or [s.rfind(" ", 0, 221)])
        if cut < 1:
            raise ValueError("Unbroken token exceeds 220 characters")
        yield s[:cut]
        s = s[cut + 1 :]
    if s:
        yield s


def plan(book: tuple, p: dict, preview: bool = False) -> Path:
    meta, chapters, cover = book
    entries = []
    for title, paras in chapters:
        parts = []
        paragraphs = []
        for raw in paras:
            normal = clean(raw)
            spoken = normal
            for k, v in p.get("dictionary", {}).items():
                spoken = re.sub(
                    r"(?<!\w)" + re.escape(k) + r"(?!\w)", lambda _: v, spoken
                )
            if not spoken.strip():
                raise ValueError("Empty paragraph after normalization")
            paragraphs.append({"original": raw, "normalized": normal, "spoken": spoken})
            for s in chunks(spoken):
                key = hashlib.sha256(
                    json.dumps([1, FILES, p, s], sort_keys=True).encode()
                ).hexdigest()
                parts.append(dict(text=s, key=key, pause=p["sentence_ms"]))
            parts[-1]["pause"] = p["paragraph_ms"]
            if preview and len(parts) >= 3:
                break
        if preview:
            parts = parts[:3]
        parts[-1]["pause"] = p["chapter_ms"]
        entries.append(dict(title=title, parts=parts, paragraphs=paragraphs))
        if preview:
            break
    folder = HOME / "jobs" / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    if cover:
        atomic(folder / "cover", cover)
    j = dict(
        meta=meta,
        chapters=entries,
        profile=p,
        state="pending",
        done=0,
        cover=bool(cover),
        models=FILES,
    )
    save(folder, j)
    print(folder, flush=True)
    return folder


def check(a, part, speed):
    if not len(a) or not np.isfinite(a).all() or np.max(abs(a)) < 0.0001:
        raise ValueError("Empty or invalid speech")
    seconds = len(a) / 24000
    rate = len(part["text"].split()) / seconds / speed
    issues = []
    if seconds < 0.15 or rate > 7 or rate < 0.38:
        issues.append("duration")
    if np.mean(abs(a) < 0.0001) > 0.65:
        issues.append("silence")
    if np.max(abs(a)) >= 1:
        issues.append("peak")
    return issues


def cached(file):
    data = file.read_bytes()
    if hashlib.sha256(data[32:]).digest() != data[:32]:
        raise ValueError("Cache checksum mismatch")
    return np.frombuffer(data[32:], "<f4")


def render(folder: Path, j: dict, redo: int = 0, chapter: int = 0) -> None:
    paths = models()
    if j["models"] != FILES:
        raise ValueError("Model version changed")
    cache = HOME / "cache"
    cache.mkdir(exist_ok=True)
    p = j["profile"]
    parts = [s for c in j["chapters"] for s in c["parts"]]
    forced = set()
    if chapter:
        forced = {s["key"] for s in j["chapters"][chapter - 1]["parts"]}
    for s in parts:
        if not re.fullmatch("[a-f0-9]{64}", s["key"]):
            raise ValueError("Invalid cache key")
    # Count uncached work so a reused chapter does not inflate the ETA.
    missing = {s["key"] for s in parts if not (cache / s["key"]).is_file()}
    remaining = missing | forced
    if redo:
        remaining.add(parts[redo - 1]["key"])
    synthesized = 0
    engine = None
    start = time.monotonic()
    generated = 0
    atomic(folder / "progress", b"0")
    j.update(state="rendering", done=0)
    save(folder, j)
    for i, s in enumerate(parts, 1):
        file = cache / s["key"]
        try:
            if i == redo or s["key"] in forced:
                raise ValueError()
            a = cached(file)
            issues = check(a, s, p["speed"])
        except (OSError, ValueError):
            if engine is None:
                from kokoro_onnx import Kokoro

                engine = Kokoro(*paths)
                style = sum(
                    engine.get_voice_style(v) * w for v, w in p["voices"].items()
                )
            a, sr = engine.create(
                s["text"],
                voice=style,
                lang=p["language"],
                speed=p["speed"],
                sentence_pause=p["sentence_ms"] / 1000,
            )
            if sr != 24000 or a.ndim != 1:
                raise ValueError("Expected mono 24 kHz")
            issues = check(a, s, p["speed"])
            data = a.astype("<f4").tobytes()
            atomic(file, hashlib.sha256(data).digest() + data)
            generated += len(a) / 24000
            synthesized += 1
        remaining.discard(s["key"])
        s.update(samples=len(a), issues=issues)
        j["done"] = i
        atomic(folder / "progress", str(i).encode())
        elapsed = time.monotonic() - start
        eta = (
            f"{elapsed * len(remaining) / synthesized:.0f}s"
            if synthesized
            else ("pending" if remaining else "0s")
        )
        print(
            f"{i}/{len(parts)} {elapsed:.1f}s ETA {eta} {generated / elapsed:.2f}x",
            flush=True,
        )
    j.update(state="rendered", seconds=elapsed, new_audio=generated)
    save(folder, j)
