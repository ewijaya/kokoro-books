import json
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path


def calibre(root: Path, action: str, value: str | None) -> Path | None:
    root = root.expanduser().resolve()
    db = root / "metadata.db"
    if not db.is_file():
        raise ValueError("No Calibre metadata.db under --library")
    if any(Path(str(db) + s).exists() for s in ("-wal", "-journal")):
        raise ValueError("Close Calibre and retry after pending transactions finish")
    if action in ("list", "search"):
        exe = (
            shutil.which("calibredb")
            or "/Applications/calibre.app/Contents/MacOS/calibredb"
        )
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copyfile(db, Path(tmp) / db.name)
            data = json.loads(
                subprocess.check_output(
                    [exe, "list", "--with-library", tmp, "--for-machine"]
                )
            )
            for row in data:
                line = f"{row['id']}  {row['title']} — {row['authors']}"
                if not value or value.casefold() in line.casefold():
                    print(line)
        return None
    # calibredb omits formats when a snapshot lacks the book files.
    with sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True) as con:
        for folder, name, fmt in con.execute(
            "SELECT books.path,data.name,lower(data.format) FROM books JOIN data ON books.id=data.book WHERE books.id=? ORDER BY lower(data.format)",
            (int(value),),
        ):
            file = (root / folder / (name + "." + fmt)).resolve()
            if (
                fmt in ("epub", "pdf", "txt")
                and file.is_relative_to(root)
                and file.is_file()
            ):
                return file
    raise ValueError("No readable EPUB, PDF or TXT for this ID")
