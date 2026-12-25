"""Find names Kokoro may mispronounce, and test respellings against its phonemizer.

uv run python names.py scan 4925 --chapters 1,7-115 --profile george-spanish
uv run python names.py try "Hosema-reea" "Escrivá" --lang en-gb
"""

import argparse
import collections
import re
from pathlib import Path

from kokoro_onnx.tokenizer import Tokenizer

from kokoro_books.books import load, selection
from kokoro_books.library import calibre
from kokoro_books.profiles import profile


def scan(a):
    path = Path(a.book) if not a.book.isdigit() else calibre(a.library, "convert", a.book)
    _, chapters, _ = load(path)
    picked = [chapters[i] for i in selection(a.chapters, len(chapters))]
    text = "\n".join(t + "\n" + "\n".join(p) for t, p in picked)
    p = profile(a.profile)
    known = set(p.get("dictionary", {}))
    words = set(Path("/usr/share/dict/words").read_text().split())
    accented = collections.Counter(re.findall(r"\b\w*[À-ÿ]\w*\b", text))
    # Capitalised words not at a sentence start and not in the system dictionary.
    caps = collections.Counter(re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]+\b", text))
    rare = {w: c for w, c in caps.items()
            if c >= a.min and w not in words and w.lower() not in words}
    tok = Tokenizer()
    lang = p["language"]
    print(f"{'count':>5}  {'word':20s} {'in profile':10s} phonemes ({lang})")
    for w, c in sorted({**rare, **accented}.items(), key=lambda x: -x[1])[: a.top]:
        print(f"{c:5d}  {w:20s} {'yes' if w in known else '':10s} {tok.phonemize(w, lang)}")


def try_(a):
    tok = Tokenizer()
    for w in a.words:
        print(f"{w:24s} {tok.phonemize(w, a.lang)}")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="list likely problem names in the chosen chapters")
    s.add_argument("book", help="Calibre ID or file path")
    s.add_argument("--chapters")
    s.add_argument("--profile", default="heart")
    s.add_argument("--library", type=Path, default=Path.home() / "Calibre Library")
    s.add_argument("--min", type=int, default=2, help="minimum occurrences")
    s.add_argument("--top", type=int, default=150)
    t = sub.add_parser("try", help="phonemize candidate respellings")
    t.add_argument("words", nargs="+")
    t.add_argument("--lang", default="en-gb")
    a = p.parse_args()
    {"scan": scan, "try": try_}[a.cmd](a)


if __name__ == "__main__":
    main()
