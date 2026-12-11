"""Import selected Markdown, text or text-bearing PDFs into a project-scoped SQLite library."""

import argparse
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import shutil
import subprocess
import sys
import unicodedata

PROJECT = Path(__file__).resolve().parents[1]
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
APPLICATION_ID = 0x43454B42  # CEKB


def library_path():
    custom = os.environ.get("CHATELECTRA_KB_LIBRARY")
    if custom:
        return Path(custom).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_DATA_HOME")
    checkout = hashlib.sha256(str(PROJECT).encode()).hexdigest()[:12]
    return (
        Path(base or Path.home() / ".local/share")
        / "ChatElectra"
        / "libraries"
        / checkout
        / "notes.sqlite3"
    )


def read_only():
    path = library_path()
    if not path.is_file():
        return None
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
        db.close()
        return None
    return db


def directory_text(text):
    return unicodedata.normalize("NFKC", text).casefold().translate({0x2010: "-", 0x2011: "-"})


def scopes(match=None):
    db = read_only()
    if db is None:
        return {}
    with closing(db):
        label = "本机导入的工程资料，须核对适用版本及来源。"
        if match is None:
            return {scope: label for (scope,) in db.execute("SELECT DISTINCT scope FROM documents ORDER BY scope")}
        term = directory_text(match)
        # Filter current document metadata only. Prior revisions and source text
        # remain accessible through the existing revision-bound source lookup.
        return {scope: label for scope, key, title in db.execute("SELECT scope,id,title FROM documents ORDER BY scope")
                if any(term in directory_text(s) for s in (scope, key, title, label))}


def sections(text):
    """Preserve source line numbers and heading context, with bounded retrieval chunks."""
    title, lines, start, length = "", [], 1, 0
    for number, line in enumerate(text.splitlines(), 1):
        heading = re.fullmatch(r"#{1,6}\s+(.+?)\s*", line)
        if lines and (heading or length + len(line) > 1500):
            if any(v.strip() for v in lines):
                yield title, start, number - 1, "\n".join(lines)
            lines, length, start = [], 0, number
        if heading:
            title = heading[1]
        lines.append(line)
        length += len(line) + 1
    if any(v.strip() for v in lines):
        yield title, start, start + len(lines) - 1, "\n".join(lines)


@dataclass(frozen=True)
class Document:
    text: str
    digest: str
    pdf: bytes | None = None


def pdf_pages(text):
    # Poppler emits a form feed after each physical page, including blank pages.
    return text.removesuffix("\f").split("\f")


def read_document(path):
    if path.suffix.lower() == ".pdf":
        extractor = shutil.which("pdftotext")
        if not extractor:
            raise ValueError("Install Poppler pdftotext to import PDF files.")
        original = path.read_bytes()
        extracted = subprocess.run(
            [extractor, "-layout", "-enc", "UTF-8", "-", "-"],
            input=original,
            capture_output=True,
            check=False,
        )
        if extracted.returncode:
            raise ValueError(
                "pdftotext could not extract this PDF: "
                + extracted.stderr.decode("utf8", errors="replace").strip()[:300]
            )
        text = extracted.stdout.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip():
            raise ValueError(
                "No extractable text in this PDF. A text or OCR version is needed."
            )
        return Document(text, hashlib.sha256(original).hexdigest(), original)
    if path.suffix.lower() not in {".md", ".txt"}:
        raise ValueError(
            "Use a UTF-8 Markdown, plain text, or text-bearing PDF document."
        )
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip() or "\0" in text:
        raise ValueError("The document must contain text.")
    if any(len(line) > 3000 for line in text.splitlines()):
        raise ValueError("Split lines longer than 3000 characters before indexing.")
    return Document(text, hashlib.sha256(text.encode()).hexdigest())


def current_cards(db):
    documents = db.execute("""SELECT d.scope,d.id,d.digest,d.title,v.body,p.digest IS NOT NULL
        FROM documents d JOIN versions v USING(scope,id,digest)
        LEFT JOIN pdf_originals p USING(scope,id,digest) ORDER BY d.scope,d.id""")
    for scope, doc, revision, label, body, is_pdf in documents:
        pages = pdf_pages(body) if is_pdf else [body]
        for page, page_text in enumerate(pages, 1):
            for heading, first, last, chunk in sections(page_text):
                locator = f"L{first}-L{last}"
                suffix = str(first)
                citation = {
                    "source": doc,
                    "title": label,
                    "origin": "local-import",
                    "sha256": revision,
                    "revision": revision,
                    "excerpt": chunk,
                }
                if is_pdf:
                    locator = f"p. {page}, {locator}"
                    suffix = f"p{page}-{first}"
                    citation.update(page=page, mediaType="application/pdf")
                citation["locator"] = locator
                yield {
                    "id": f"{scope}/{doc}/{revision}/{suffix}",
                    "scope": scope,
                    "title": label + (" · " + heading if heading else ""),
                    "summary": chunk,
                    "keywords": [doc],
                    "requires": "工程本地资料，查明其有效板版、器件及批准状态后再用于设计。",
                    "citations": [citation],
                }


def import_file(path, scope, key, title):
    from kb import populate_rows

    if not title.strip():
        raise ValueError("A document title is required.")
    if (
        not scope.startswith("project:")
        or not IDENTIFIER.fullmatch(scope[8:])
        or not IDENTIFIER.fullmatch(key)
    ):
        raise ValueError(
            "Use project:<lowercase-name> as scope and a lowercase document ID."
        )
    document = read_document(path)
    digest = document.digest
    location = library_path()
    location.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(location, timeout=20)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        application_id = db.execute("PRAGMA application_id").fetchone()[0]
        if application_id != APPLICATION_ID:
            if (
                application_id
                or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            ):
                raise ValueError(
                    "Choose an empty file or an existing ChatElectra project library."
                )
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        db.execute(
            "CREATE TABLE IF NOT EXISTS versions(scope TEXT,id TEXT,digest TEXT,body TEXT,PRIMARY KEY(scope,id,digest))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS documents(scope TEXT,id TEXT,digest TEXT,title TEXT,PRIMARY KEY(scope,id))"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS pdf_originals(
            scope TEXT,id TEXT,digest TEXT,content BLOB NOT NULL,PRIMARY KEY(scope,id,digest))""")
        identity = (scope, key, digest)
        stored = db.execute(
            """SELECT p.digest IS NOT NULL FROM versions v
            LEFT JOIN pdf_originals p USING(scope,id,digest)
            WHERE v.scope=? AND v.id=? AND v.digest=?""",
            identity,
        ).fetchone()
        if stored and bool(stored[0]) != (document.pdf is not None):
            raise ValueError(
                "The same revision was archived with a different file type. Use another document ID."
            )
        current = db.execute(
            "SELECT digest,title FROM documents WHERE scope=? AND id=?", (scope, key)
        ).fetchone()
        if current != (digest, title):
            db.execute(
                "INSERT OR IGNORE INTO versions VALUES(?,?,?,?)",
                (scope, key, digest, document.text),
            )
            if document.pdf is not None:
                db.execute(
                    "INSERT OR IGNORE INTO pdf_originals VALUES(?,?,?,?)",
                    (*identity, document.pdf),
                )
            db.execute(
                "INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET digest=excluded.digest,title=excluded.title",
                (scope, key, digest, title),
            )
            rows = list(current_cards(db))
            version = hashlib.sha256(
                json.dumps(
                    [(r["id"], r["title"]) for r in rows], ensure_ascii=False
                ).encode()
            ).hexdigest()
            populate_rows(db, rows, version)
    result = {
        "scope": scope,
        "document": key,
        "sha256": digest,
        "changed": current != (digest, title),
    }
    if document.pdf is not None:
        pages = pdf_pages(document.text)
        result.update(
            pages=len(pages),
            pagesWithoutText=[n for n, page in enumerate(pages, 1) if not page.strip()],
        )
    return result


def source(scope, key, revision, page=None, output=None):
    db = read_only()
    if db is not None:
        with closing(db):
            row = db.execute(
                "SELECT body FROM versions WHERE scope=? AND id=? AND digest=?",
                (scope, key, revision),
            ).fetchone()
            if row is not None:
                result = {"scope": scope, "document": key, "sha256": revision}
                text = row[0]
                if page is None and output is None:
                    return {**result, "text": text}
                table = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='pdf_originals'"
                ).fetchone()
                identity = (scope, key, revision)
                is_pdf = (
                    table
                    and db.execute(
                        "SELECT 1 FROM pdf_originals WHERE scope=? AND id=? AND digest=?",
                        identity,
                    ).fetchone()
                )
                if page is not None:
                    pages = pdf_pages(text)
                    if not is_pdf or not 1 <= page <= len(pages):
                        raise ValueError(
                            "Choose an existing physical page of a PDF revision."
                        )
                    return {**result, "page": page, "text": pages[page - 1]}
                data = (
                    db.execute(
                        "SELECT content FROM pdf_originals WHERE scope=? AND id=? AND digest=?",
                        identity,
                    ).fetchone()[0]
                    if is_pdf
                    else text.encode("utf8")
                )
                if hashlib.sha256(data).hexdigest() != revision:
                    raise ValueError("Stored revision does not match its SHA-256.")
                with output.open("xb") as file:
                    file.write(data)
                return {**result, "exported": str(output), "bytes": len(data)}
    raise ValueError("No such document revision in this local library")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("import")
    add.add_argument("file", type=Path)
    add.add_argument("--title", required=True)
    get = commands.add_parser("source")
    get.add_argument("--sha256", required=True)
    selection = get.add_mutually_exclusive_group()
    selection.add_argument(
        "--page", type=int, help="Read the extracted text of a physical PDF page"
    )
    selection.add_argument("--out", type=Path, help="Export the version to a new file")
    for cmd in (add, get):
        cmd.add_argument("--scope", required=True)
        cmd.add_argument("--id", required=True)
    args = parser.parse_args()
    try:
        result = (
            import_file(args.file, args.scope, args.id, args.title)
            if args.command == "import"
            else source(args.scope, args.id, args.sha256, args.page, args.out)
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as err:
        parser.exit(1, str(err) + "\n")
