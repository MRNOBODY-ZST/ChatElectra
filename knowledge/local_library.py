"""Import explicitly chosen local Markdown/text notes into a project-scoped SQLite library."""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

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


def scopes():
    db = read_only()
    if db is None:
        return {}
    with closing(db):
        return {
            scope: "本机导入的工程资料，须核对适用版本及来源。"
            for (scope,) in db.execute(
                "SELECT DISTINCT scope FROM documents ORDER BY scope"
            )
        }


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
    if path.suffix.lower() not in {".md", ".txt"}:
        raise ValueError("Use a UTF-8 Markdown or plain text document.")
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip() or "\0" in text:
        raise ValueError("The document must contain text.")
    if any(len(line) > 3000 for line in text.splitlines()):
        raise ValueError("Split lines longer than 3000 characters before indexing.")
    digest = hashlib.sha256(text.encode()).hexdigest()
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
        current = db.execute(
            "SELECT digest,title FROM documents WHERE scope=? AND id=?", (scope, key)
        ).fetchone()
        if current != (digest, title):
            db.execute(
                "INSERT OR IGNORE INTO versions VALUES(?,?,?,?)",
                (scope, key, digest, text),
            )
            db.execute(
                "INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET digest=excluded.digest,title=excluded.title",
                (scope, key, digest, title),
            )
            rows = []
            for (
                saved_scope,
                doc,
                revision,
                label,
                body,
            ) in db.execute("""SELECT scope,id,digest,title,body FROM documents
                    JOIN versions USING(scope,id,digest) ORDER BY scope,id"""):
                for heading, first, last, chunk in sections(body):
                    rows.append(
                        {
                            "id": f"{saved_scope}/{doc}/{revision}/{first}",
                            "scope": saved_scope,
                            "title": label + (" · " + heading if heading else ""),
                            "summary": chunk,
                            "keywords": [doc],
                            "requires": "工程本地资料，查明其有效板版、器件及批准状态后再用于设计。",
                            "citations": [
                                {
                                    "source": doc,
                                    "title": label,
                                    "origin": "local-import",
                                    "sha256": revision,
                                    "revision": revision,
                                    "locator": f"L{first}-L{last}",
                                    "excerpt": chunk,
                                }
                            ],
                        }
                    )
            version = hashlib.sha256(
                json.dumps(
                    [(r["id"], r["title"]) for r in rows], ensure_ascii=False
                ).encode()
            ).hexdigest()
            populate_rows(db, rows, version)
    return {
        "scope": scope,
        "document": key,
        "sha256": digest,
        "changed": current != (digest, title),
    }


def source(scope, key, revision):
    db = read_only()
    if db is not None:
        with closing(db):
            row = db.execute(
                "SELECT body FROM versions WHERE scope=? AND id=? AND digest=?",
                (scope, key, revision),
            ).fetchone()
            if row is not None:
                return {
                    "scope": scope,
                    "document": key,
                    "sha256": revision,
                    "text": row[0],
                }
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
    for cmd in (add, get):
        cmd.add_argument("--scope", required=True)
        cmd.add_argument("--id", required=True)
    args = parser.parse_args()
    try:
        result = (
            import_file(args.file, args.scope, args.id, args.title)
            if args.command == "import"
            else source(args.scope, args.id, args.sha256)
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as err:
        parser.exit(1, str(err) + "\n")
