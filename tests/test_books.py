from zipfile import ZipFile

import pytest
from pypdf import PdfWriter

from kokoro_books.books import clean, load, selection


def test_spine(tmp_path):
    f = tmp_path / "book.epub"
    with ZipFile(f, "w") as z:
        z.writestr(
            "META-INF/container.xml",
            '<container><rootfile full-path="O/p"/></container>',
        )
        z.writestr(
            "O/p",
            """<package><metadata><title>The Clock</title><creator>Author</creator></metadata>
  <manifest><item id="b" href="b"/><item id="a" href="a"/><item id="toc" properties="nav" href="nav"/>
  <item id="ncx" media-type="application/x-dtbncx+xml" href="n"/></manifest>
  <spine><itemref idref="toc"/><itemref idref="a"/><itemref idref="b"/><itemref idref="a"/></spine></package>""",
        )
        z.writestr(
            "O/nav",
            """<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><a href="a#bell">Bell</a></nav></body></html>""",
        )
        z.writestr(
            "O/n",
            """<ncx><navPoint><navLabel><text>Night</text></navLabel><content src="a#night"/></navPoint></ncx>""",
        )
        z.writestr(
            "O/a",
            """<html xmlns:epub="http://www.idpf.org/2007/ops"><body><section id="bell"><p>The <i>bell</i> rang.</p><aside epub:type="footnote">Note</aside></section><p id="night">It was late.</p></body></html>""",
        )
        z.writestr("O/b", "<html><body><h2>Dawn</h2><p>Day broke.</p></body></html>")
    m, c, _ = load(f, notes=False)
    assert m["title"] == "The Clock"
    assert c == [
        ("Bell", ["The bell rang."]),
        ("Night", ["It was late."]),
        ("Dawn", ["Day broke."]),
    ]
    assert load(f)[1][0][1][-1] == "Note"
    with ZipFile(f, "a") as z:
        z.writestr("META-INF/encryption.xml", "")
    with pytest.raises(ValueError):
        load(f)


def test_blank_pdf(tmp_path):
    pdf = PdfWriter()
    pdf.add_blank_page(width=100, height=100)
    f = tmp_path / "empty.pdf"
    pdf.write(str(f))
    with pytest.raises(ValueError, match="Page 1"):
        load(f)


def test_normalize():
    assert clean(" e\u0301 \n sun\u00adlight\n ") == "é sunlight"


@pytest.mark.parametrize("spec", ["3-2", "0", "2,1", "2,2", "4"])
def test_bad_ranges(spec):
    with pytest.raises(ValueError):
        selection(spec, 3)


def test_range():
    assert selection("1,3-4", 5) == [0, 2, 3]


def test_both_pdf_margins(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import pypdf

    class Page:
        def __init__(self, i):
            self.i = i

        def extract_text(self):
            return f"Banner\nLine {self.i}\nFooter"

    monkeypatch.setattr(
        pypdf,
        "PdfReader",
        lambda _: SimpleNamespace(
            is_encrypted=False, pages=[Page(i) for i in range(5)]
        ),
    )
    _, chapters, _ = load(tmp_path / "input.pdf", "2-5")
    assert chapters == [(f"Page {i + 1}", [f"Line {i}"]) for i in range(1, 5)]
