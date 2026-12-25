import json
import re
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .studio import HOME, atomic, cached, save


def verify(file: Path, expected=None) -> dict:
    info = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-show_format",
                "-show_chapters",
                "-show_streams",
                "-of",
                "json",
                str(file),
            ]
        )
    )
    streams = info["streams"]
    audio = [x for x in streams if x["codec_type"] == "audio"]
    if (
        len(audio) != 1
        or audio[0]["codec_name"] != "aac"
        or audio[0]["channels"] != 1
        or audio[0]["sample_rate"] != "24000"
    ):
        raise ValueError("Expected a single 24 kHz mono AAC track")
    duration = float(audio[0]["duration"])
    cover = any(x["disposition"]["attached_pic"] for x in streams)
    tags = info["format"].get("tags", {})
    chapters = []
    end = 0
    for c in info["chapters"]:
        start = float(c["start_time"])
        title = c.get("tags", {}).get("title")
        if abs(start - end) > 0.01 or not title:
            raise ValueError("Missing title or discontinuous chapters")
        end = float(c["end_time"])
        if end <= start:
            raise ValueError("Empty chapter")
        chapters.append([title, start, end])
    if not chapters or abs(duration - end) > 0.12 or not tags.get("title"):
        raise ValueError("Missing metadata or incomplete timeline")
    if expected:
        if (
            expected.get("track_language")
            and audio[0].get("tags", {}).get("language", "und")
            != expected["track_language"]
        ):
            raise ValueError("Track language mismatch")
        if cover != expected["cover"] or len(chapters) != len(expected["timeline"]):
            raise ValueError("Cover or chapter count mismatch")
        for (title, start, end), (label, a, b) in zip(chapters, expected["timeline"]):
            if title != label or max(abs(start - a), abs(end - b)) > 0.01:
                raise ValueError("Chapter mismatch")
        for k, v in expected["tags"].items():
            if tags.get(k) != v:
                raise ValueError(f"Metadata mismatch for {k}")
    decoded = 0
    peak = 0.0
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(file),
        "-map",
        "0:a",
        "-f",
        "f32le",
        "-",
    ]
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        while block := proc.stdout.read(96000):
            samples = np.frombuffer(block, "<f4")
            if not np.isfinite(samples).all():
                raise ValueError("Invalid decoded samples")
            decoded += len(samples)
            peak = max(peak, float(np.max(abs(samples))))
        if proc.wait() or peak < 0.0001 or abs(decoded / 24000 - duration) > 0.12:
            raise ValueError("Incomplete or silent AAC stream")
    if peak >= 1:
        raise ValueError("Decoded audio reaches clipping level")
    return dict(peak=peak, duration=duration, cover=cover, tags=tags, chapters=chapters)


def package(folder: Path, j: dict):
    meta = j["meta"]
    j.setdefault("bitrate", 64)
    tags = dict(
        title=meta.get("title") or "Untitled",
        artist=meta.get("creator") or "Unknown",
        composer=j["profile"]["name"],
        genre="Audiobook",
        comment="Narrator "
        + j["profile"]["name"]
        + " / "
        + (meta.get("language") or j["profile"]["language"]),
    )
    j["tags"] = tags
    timeline = j["timeline"] = []
    metadata = [";FFMETADATA1"]
    total = 0
    issues = {}
    for c in j["chapters"]:
        start = total
        for s in c["parts"]:
            total += s["samples"] + 24 * s["pause"]
            if s["issues"]:
                issues.setdefault(c["title"], []).append([s["key"], s["issues"]])
        title = c["title"]
        timeline.append([title, start / 24000, total / 24000])
        escaped = "".join("\\" + x if x in "\\;#=" else x for x in title)
        metadata.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/24000",
                f"START={start}",
                f"END={total}",
                "title=" + escaped,
            ]
        )
    atomic(folder / "chapters.ffmeta", ("\n".join(metadata) + "\n").encode())
    raw = ["-f", "f32le", "-ar", "24000", "-ac", "1", "-i", "pipe:0"]

    def feed(proc):
        with proc.stdin as pipe:
            for c in j["chapters"]:
                for s in c["parts"]:
                    a = cached(HOME / "cache" / s["key"])
                    if len(a) != s["samples"]:
                        raise ValueError("Cache length changed")
                    pipe.write(a.tobytes())
                    pipe.write(bytes(96 * s["pause"]))

    # Measure once, then apply a fixed gain. Single-pass loudnorm resamples to
    # 192 kHz and took most of the packaging time.
    j["state"] = "packaging"
    save(folder, j)
    measure = ["ffmpeg", "-v", "info", "-nostats", *raw]
    measure += ["-af", "ebur128=framelog=quiet", "-f", "null", "-"]
    with sp.Popen(measure, stdin=sp.PIPE, stderr=sp.PIPE) as proc:
        with ThreadPoolExecutor(1) as pool:
            log = pool.submit(proc.stderr.read)
            feed(proc)
            summary = log.result().decode(errors="replace").rpartition("Summary:")[2]
        if proc.wait():
            raise ValueError("Loudness measurement failed")
    loudness = float(re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)[1])
    gain = -19 - loudness if loudness > -70 else 0.0
    j["gain_db"] = round(gain, 2)
    cmd = ["ffmpeg", "-y", "-v", "error", *raw, "-f", "ffmetadata"]
    cmd += ["-i", "chapters.ffmeta"]
    if j["cover"]:
        cmd += [
            "-protocol_whitelist",
            "file",
            "-f",
            "image2",
            "-pattern_type",
            "none",
            "-c:v",
            "png"
            if (folder / "cover").read_bytes().startswith(b"\x89PNG")
            else "mjpeg",
            "-i",
            "cover",
        ]
    cmd += ["-map", "0:a", "-map_metadata", "1", "-map_chapters", "1"]
    if j["cover"]:
        cmd += ["-map", "2:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic"]
    for k, v in tags.items():
        cmd += ["-metadata", k + "=" + v]
    lang = {"en": "eng", "en-us": "eng", "en-gb": "eng"}.get(
        meta.get("language", "").lower(), "und"
    )
    j["track_language"] = lang
    cmd += [
        "-metadata:s:a:0",
        "language=" + lang,
        "-metadata",
        "media_type=2",
        "-af",
        # A 0.7 sample limit keeps AAC true peaks under -2 dBTP.
        f"volume={gain:.2f}dB,"
        "alimiter=limit=0.7:level=0:attack=5:release=50:latency=1",
        "-c:a",
        "aac",
        "-b:a",
        str(j["bitrate"]) + "k",
        "-f",
        "ipod",
        "partial.m4b",
    ]
    with sp.Popen(cmd, cwd=folder, stdin=sp.PIPE) as proc:
        feed(proc)
        if proc.wait():
            raise ValueError("Encoding failed")
    tmp = folder / "partial.m4b"
    report = verify(tmp, j)
    report["warnings"] = issues
    out = folder / "book.m4b"
    tmp.replace(out)
    atomic(folder / "quality.json", json.dumps(report, indent=2).encode())
    j["state"] = "complete"
    save(folder, j)
    print(out, len(issues), "chapters with warnings")
