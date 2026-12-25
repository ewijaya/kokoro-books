"""Tracked share links: a Cloudflare Worker (link_worker.js) redirects
<url>/<slug> to the real file and counts taps in Workers KV.

python3 scripts/links.py stats              # taps per book
python3 scripts/links.py add <slug> <url> --title "..." [--alias short-name]

Settings live in ~/.config/kokoro-books/links.json ({"url", "kv_namespace"}).
CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID come from the environment or
~/.secrets; the token needs Workers KV Storage Edit. With TINYURL_API_TOKEN
the tracked link is wrapped in tinyurl.com/<alias> so recipients see a short URL.
"""

import argparse
import datetime
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".config" / "kokoro-books" / "links.json"


def secret(name):
    if os.environ.get(name):
        return os.environ[name]
    for line in (Path.home() / ".secrets").read_text().splitlines():
        m = re.match(rf"\s*(?:export\s+)?{name}=(.*)", line)
        if m:
            return m[1].strip().strip("'\"")
    raise SystemExit(f"{name} not set")


def configured():
    return CONFIG.exists()


def _kv(path, method="GET", data=None):
    c = json.loads(CONFIG.read_text())
    base = (f"https://api.cloudflare.com/client/v4/accounts/{secret('CLOUDFLARE_ACCOUNT_ID')}"
            f"/storage/kv/namespaces/{c['kv_namespace']}")
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {secret('CLOUDFLARE_API_TOKEN')}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def add(slug, url, title):
    """Register a link and return the tracked URL."""
    value = json.dumps(dict(url=url, title=title)).encode()
    _kv("/values/" + urllib.parse.quote(f"link:{slug}", safe=""), "PUT", value)
    return f"{json.loads(CONFIG.read_text())['url']}/{slug}"


def shorten(url, alias):
    """tinyurl.com/<alias>-audiobook for url (audiobook-<alias> if taken).

    Returns None without a TinyURL token or when both aliases are taken."""
    try:
        token = secret("TINYURL_API_TOKEN")
    except SystemExit:
        return None
    alias = re.sub(r"-audiobook$", "", alias)[:20]
    for name in (f"{alias}-audiobook", f"audiobook-{alias}"):
        body = json.dumps(dict(url=url, domain="tinyurl.com", alias=name)).encode()
        req = urllib.request.Request("https://api.tinyurl.com/create", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())["data"]["tiny_url"]
        except urllib.error.HTTPError:
            continue  # alias taken
    return None


def alias(title):
    """Title words without a leading article, at most 20 characters, so that
    "-audiobook" still fits TinyURL's 30-character alias limit."""
    words = slugify(title).split("-")
    if words[0] in ("the", "a", "an") and len(words) > 1:
        words = words[1:]
    out = words[0]
    for w in words[1:]:
        if len(out) + 1 + len(w) > 20:
            break
        out += "-" + w
    return out


def stats():
    keys, cursor = [], ""
    while True:
        page = json.loads(_kv(f"/keys?limit=1000&cursor={cursor}"))
        keys += [k["name"] for k in page["result"]]
        cursor = page["result_info"].get("cursor")
        if not cursor:
            break
    get = lambda k: _kv("/values/" + urllib.parse.quote(k, safe="")).decode()  # noqa: E731
    slugs = sorted(k.split(":", 1)[1] for k in keys if k.startswith("link:"))
    print(f"{'human':>6} {'bot':>5}  {'last 7 days':<11}  book")
    for s in slugs:
        title = json.loads(get(f"link:{s}"))["title"]
        human = int(get(f"count:{s}:human")) if f"count:{s}:human" in keys else 0
        bot = int(get(f"count:{s}:bot")) if f"count:{s}:bot" in keys else 0
        since = (datetime.date.today() - datetime.timedelta(days=6)).isoformat()
        recent = sum(int(get(k)) for k in keys
                     if k.startswith(f"day:{s}:") and k.rsplit(":", 1)[1] >= since)
        print(f"{human:6d} {bot:5d}  {recent:<11d}  {title}  ({s})")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    a = sub.add_parser("add")
    a.add_argument("slug")
    a.add_argument("url")
    a.add_argument("--title", default="")
    a.add_argument("--alias")
    args = p.parse_args()
    if args.cmd == "stats":
        stats()
    else:
        tracked = add(slugify(args.slug), args.url, args.title or args.slug)
        print(shorten(tracked, args.alias or alias(args.slug)) or tracked)


if __name__ == "__main__":
    main()
