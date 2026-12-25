import posixpath as pp
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

from lxml import etree as xml


def clean(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s.replace("\xad", "")).split())


def resolve(base: str, link: str) -> str:
    return pp.normpath(pp.join(pp.dirname(base), unquote(link)))


def epub(path: Path, notes=True) -> tuple:
    with ZipFile(path) as z:
        if "META-INF/encryption.xml" in z.namelist():
            raise ValueError("Encrypted resources unsupported")
        if sum(i.file_size for i in z.infolist()) > 512 * 1024**2:
            raise ValueError("Archive too large")

        def read(name):
            root = xml.fromstring(
                z.read(name), xml.XMLParser(resolve_entities=False, no_network=True)
            )
            for e in root.iter():
                if isinstance(e.tag, str):
                    e.tag = xml.QName(e).localname
            return root

        opf = read("META-INF/container.xml").find(".//rootfile").get("full-path")
        package = read(opf)
        meta = {
            k: clean(", ".join(x.text or "" for x in package.findall("metadata/" + k)))
            for k in ("title", "language", "subject")
        }
        # Catalogue order "Urbano, Pilar" reads as "Pilar Urbano".
        meta["creator"] = clean(", ".join(
            re.sub(r"^([^,]+),\s*([^,]+)$", r"\2 \1", clean(x.text or ""))
            for x in package.findall("metadata/creator")
        ))
        items = {
            x.get("id"): resolve(opf, x.get("href"))
            for x in package.findall("manifest/item")
        }
        toc = {}
        cover = None
        for x in package.findall("manifest/item"):
            name = items[x.get("id")]
            props = x.get("properties", "").split()
            if "cover-image" in props or package.xpath(
                'metadata/meta[@name="cover"]/@content'
            ) == [x.get("id")]:
                cover = z.read(name)
            if "nav" in props:
                for a in read(name).xpath(
                    '//nav[@*[local-name()="type"]="toc"]//a[@href]'
                ):
                    toc[resolve(name, a.get("href"))] = clean("".join(a.itertext()))
            if x.get("media-type") == "application/x-dtbncx+xml":
                for point in read(name).iter("navPoint"):
                    toc.setdefault(
                        resolve(name, point.find("content").get("src")),
                        clean(point.findtext("navLabel/text") or ""),
                    )
        chapters = []
        seen = set()
        pending = None
        for ref in package.findall("spine/itemref"):
            name = items[ref.get("idref")]
            if name in seen:
                continue
            seen.add(name)
            body = read(name).find("body")
            if body is None:
                raise ValueError(f"Expected XHTML body in {name}")
            headings = body.xpath("./h1|./h2|./h3")
            if headings and clean("".join(headings[0].itertext())).lower() in (
                "contents",
                "table of contents",
            ):
                for table in body.xpath("./table[.//a]"):
                    body.remove(table)
            title = toc.get(name) or pending
            lines = []
            buf = []

            def flush():
                raw = "".join(buf)
                if clean(raw):
                    lines.append(raw)
                buf.clear()

            def boundary(label):
                nonlocal title, lines
                flush()
                if lines:
                    chapters.append((title or f"Section {len(chapters) + 1}", lines))
                lines = []
                title = label

            def walk(e):
                tag = e.tag
                if (
                    not isinstance(tag, str)
                    or tag in ("nav", "script", "style")
                    or "hidden" in e.attrib
                ):
                    return
                if not notes and set(
                    e.get("{http://www.idpf.org/2007/ops}type", "").split()
                ) & {"footnote", "endnote", "noteref", "endnotes", "footnotes"}:
                    return
                label = toc.get(name + "#" + e.get("id", ""))
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    heading = clean("".join(e.itertext()))
                    if heading:
                        boundary(label or heading)
                    return
                if label:
                    boundary(label)
                block = tag in [
                    "p",
                    "div",
                    "blockquote",
                    "section",
                    "article",
                    "aside",
                    "li",
                    "tr",
                    "pre",
                    "figure",
                ]
                if block:
                    flush()
                buf.append(" " if tag in ("br", "td", "th") else e.text or "")
                for child in e:
                    walk(child)
                    buf.append(child.tail or "")
                if block:
                    flush()

            walk(body)
            flush()
            pending = None if lines else title
            boundary(None)
        return meta, chapters, cover


def selection(spec: str | None, count: int) -> list[int]:
    if not spec:
        return list(range(count))
    result = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        first, last = int(a), int(b or a)
        if not 1 <= first <= last <= count:
            raise ValueError(f"Range outside 1-{count}")
        result.extend(range(first - 1, last))
    if sorted(set(result)) != result:
        raise ValueError("Choose ascending, unique ranges")
    return result


def load(path: Path, pages=None, notes=True) -> tuple:
    import sys

    ext = path.suffix.lower()
    if pages and ext != ".pdf":
        raise ValueError("--pages requires PDF")
    if ext == ".epub":
        return epub(path, notes)
    meta = {"title": path.stem}
    if ext == ".txt":
        data = path.read_text(encoding="utf-8-sig")
        paras = [s for s in re.split(r"\n[ \t]*\n", data) if clean(s)]
        return meta, [(path.stem, paras)] if paras else [], None
    if ext != ".pdf":
        raise ValueError("Expected EPUB, PDF or UTF-8 TXT")
    from collections import Counter

    from pypdf import PdfReader

    pdf = PdfReader(path)
    if pdf.is_encrypted:
        raise ValueError("Encrypted PDFs unsupported")
    print(
        "Check PDF reading order, running headers and line breaks before narration",
        file=sys.stderr,
    )
    rows = []
    for i in selection(pages, len(pdf.pages)):
        lines = pdf.pages[i].extract_text().strip().splitlines()
        if not lines:
            raise ValueError(
                f"Page {i + 1} has no text. Exclude with --pages or OCR separately"
            )
        rows.append((i, lines))
    common = [Counter(clean(lines[k]) for _, lines in rows) for k in (0, -1)]
    chapters = []
    for i, lines in rows:
        has_body = len(lines) > 2 and any(clean(line) for line in lines[1:-1])
        for k, c in zip((0, -1), common):
            val = clean(lines[k])
            if has_body and len(val) < 80 and c[val] >= max(4, len(rows) * 0.8):
                print(
                    f"Page {i + 1}: removing repeated margin {val!r}", file=sys.stderr
                )
                lines.pop(k)
        chapters.append((f"Page {i + 1}", re.split(r"\n\s*\n", "\n".join(lines))))
    return meta, chapters, None
