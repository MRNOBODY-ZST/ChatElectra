"""Offline PCB evidence retrieval. Python 3.11+ with SQLite FTS5."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
import local_library
import ddr4_skew


DATA_DIR = Path(__file__).resolve().parent
FORMAT = "chatelectra-kb-4"
SCOPES = {
    "key-gle": "Key-Gle 三键键盘的预登记单段遮盖、真实 KEY1 断口及各版本的修复回执。",
    "holdout-v2": "六个冻结工程家族的 54 次第二轮遮盖铜段回归、宿主与模型阶段、独立诊断。",
    "avr-decoupling": "Microchip AN2519 的 AVR 电源引脚对、ADC 模拟供电与 AREF 去耦。",
    "am64x-am243x-ddr4": "TI SPRACU1A 第 2 章：AM64x / AM243x 的 DDR4 拓扑、VREF/VTT、禁布区、位交换与 byte 内走线。",
    "eco-4l-bank": "44 件、43 网、原理图关联的四层控制接口板，含两种 UART 局部改版。",
    "555-breather": "ChatElectra Type-C 充电呼吸灯练习，区分仿真、电气假设、工程检查与实测。",
    "esp32s3-crystal": "ESP32-S3 芯片外置主晶振的放置、铺铜和时钟走线。",
    "esp32s3-uart": "ESP32-S3 芯片侧 UART0 发送串阻、接收线及附近地铜。",
    "mcu-2l": "25 器件 ATmega328P-AU 两层测试采集板的冻结输入与实机结果。",
    "eco-4l": "四器件四层接口 ECO 夹具；核对已保存副本的铜与原理图关联。",
    "blocked-channel": "双层闭合铜环与垂直过孔的隔断反证、源工程恢复。",
    "lceda-pro": "ChatElectra PCB 工作流，已测宿主 4.1.128。具体数值从目标板读取。",
    "locked-guard": "仅限 locked-guard rev1 自制样板，LCEDA Pro 4.1.128 的实机记录。",
    "esp32s3-native-usb": "仅限已核实端点为 ESP32-S3 原生 USB 的差分对。单独的 USB 转串口桥需要该收发器的资料。",
    "esp32s3-layout": "乐鑫指南中 ESP32-S3 的叠层、电源与去耦、射频、Flash、SDIO、触摸和模组净空。USB、晶振、UART 另有专属范围。",
    "am64x-am243x-ddr-board": "TI SPRACU1A 第 1 章：AM64x / AM243x 的 DDR4 与 LPDDR4 通用叠层和 VDDS_DDR 旁路电容。",
    "am64x-am243x-lpddr4": "TI SPRACU1A 第 3 章：AM64x / AM243x 的 LPDDR4 端接、拓扑与交换限制。",
    "avr-hardware": "Microchip AN2519 的 AVR RESET 电路、编程调试接口、晶体负载电容与布局。电源去耦见 avr-decoupling。",
}
STOP = {"what", "the", "for", "and", "does", "with", "how", "of", "is", "a", "如何", "怎么", "什么", "是否", "请问"}
WORDS = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*[+-]?|[\u3400-\u9fff]+|[ωΩ]", re.IGNORECASE)


def terms(text):
    normalized = unicodedata.normalize("NFKC", text).casefold().translate({0x2212:"-", 0x2010:"-"})
    tokens = []
    for word in WORDS.findall(normalized):
        if "\u3400" <= word[0] <= "\u9fff":
            grams = [word[i:i + 2] for i in range(len(word) - 1)] or [word]
            tokens.extend(grams)
        else:
            # Encode exact identifiers as single FTS words, including D+/D-.
            encoded = word.replace("_", "_u").replace("-", "_h").replace("+", "_p").replace(".", "_d")
            tokens.append(encoded)
            if re.search(r"[-._]", word[1:-1]):
                tokens.extend(part for part in re.split(r"[-._]", word) if part)
    return [t for t in tokens if t not in STOP]


def read_catalog():
    cards_bytes = (DATA_DIR / "cards.json").read_bytes().replace(b"\r\n", b"\n")
    evidence_bytes = (DATA_DIR / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(FORMAT.encode() + b"\0" + cards_bytes + b"\0" + evidence_bytes).hexdigest()
    return json.loads(cards_bytes), json.loads(evidence_bytes), digest


def list_scopes(match=None, offset=0, limit=8):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("offset 需要非负整数，limit 需要 1 至 20 的整数。")
    if match is None:
        if offset or limit != 8:
            raise ValueError("卡片分页需要 match。")
        return {"defaultScope": "lceda-pro", "scopes": {**SCOPES, **local_library.scopes()}}
    if not isinstance(match, str) or not match.strip() or len(match) > 128:
        raise ValueError("match 需要 1 至 128 字符的板名、料号或主题。")

    normalize = local_library.directory_text
    term = normalize(match.strip())
    wanted = {key for key, title in SCOPES.items() if term in normalize(key) or term in normalize(title)}
    matches = []
    for card in json.loads((DATA_DIR / "cards.json").read_bytes()):
        named = term in normalize(card["id"]) or term in normalize(card["title"])
        if named or any(term in normalize(keyword) for keyword in card["keywords"]):
            wanted.add(card["scope"])
            matches.append((not named, card["scope"], card["id"], card))
    cards = [{key: card[key] for key in ("id", "title", "scope")} for *_, card in sorted(matches)]
    end = offset + limit
    scopes = {key: title for key, title in SCOPES.items() if key in wanted}
    scopes.update(local_library.scopes(match.strip()))
    return {"defaultScope": "lceda-pro", "scopes": scopes,
            "matchingCards": cards[offset:end], "totalMatchingCards": len(cards), "hasMore": end < len(cards),
            "nextOffset": end if end < len(cards) else None}


def vector_terms(tokens):
    # Light English inflection handling alongside Chinese bigrams. Keep the
    # original token and reserve derived stems for the cosine index only.
    result = list(tokens)
    for term in tokens:
        if re.fullmatch("[a-z]+", term):
            for suffix in ("ing", "ed", "s"):
                if len(term) >= len(suffix) + 3 and term.endswith(suffix):
                    result.append(term[:-len(suffix)])
                    break
    return result


def materialize(cards, evidence):
    sources = evidence["sources"]
    citations = {}
    for key, record in evidence["passages"].items():
        ref = sources[record["source"]]
        if not re.fullmatch("[0-9a-f]{64}", ref["sha256"]) or not record["excerpt"].strip():
            raise ValueError(f"Invalid source passage: {key}")
        if ref.get("format") == "pdf":
            page = record["page"]
            if type(page) is not int or page < 1 or not record["section"].strip() or not ref["revision"].strip():
                raise ValueError(f"Invalid PDF reference: {key}")
            locator = f"p. {page}, {record['section']}"
            fragment = f"page={page}"
        else:
            first, last = record["lines"]
            if not (1 <= first <= last and re.fullmatch("[0-9a-f]{40}", ref["revision"])
                    and len(record["excerpt"].splitlines()) == last - first + 1):
                raise ValueError(f"Invalid line reference: {key}")
            locator = fragment = f"L{first}-L{last}" if first != last else f"L{first}"
        citations[key] = {**ref, "source": record["source"], "id": key, "locator": locator,
                          "url": ref["url"] + "#" + fragment, "excerpt": record["excerpt"]}
    ids = set()
    for card in cards:
        if card["id"] in ids or card["scope"] not in SCOPES or not card["evidence"] or not card["requires"].strip():
            raise ValueError(f"Invalid or duplicate card: {card['id']}")
        ids.add(card["id"])
        yield {**card, "citations": [citations[key] for key in card["evidence"]]}


def sparse_vector(counts, idf):
    weights = {term: (1 + math.log(count)) * idf[term] for term, count in counts.items() if term in idf}
    norm = math.sqrt(sum(weight * weight for weight in weights.values()))
    return {term: weight / norm for term, weight in weights.items()}


def populate(db, cards, evidence, digest):
    rows = list(materialize(cards, evidence))
    populate_rows(db, rows, digest)


def populate_rows(db, rows, digest):
    documents = []
    frequencies = Counter()
    for card in rows:
        title = terms(card["title"] + " " + card["id"])
        aliases = terms(" ".join(card["keywords"]))
        summary = terms(card["summary"] + " " + card["requires"])
        weights = Counter(vector_terms(title * 3 + aliases * 2 + summary))
        frequencies.update(weights.keys())
        documents.append((card, title, aliases, summary, weights))
    idf = {term: 1 + math.log((1 + len(rows)) / (1 + df)) for term, df in frequencies.items()}
    for table in ("metadata", "cards", "passages_fts", "vector_terms_index", "term_idf"):
        db.execute(f"DROP TABLE IF EXISTS {table}")
    db.execute("CREATE TABLE metadata (digest TEXT, idf TEXT)")
    db.execute("CREATE TABLE cards (id TEXT PRIMARY KEY, scope TEXT, data TEXT, vector TEXT)")
    db.execute("CREATE INDEX cards_by_scope ON cards(scope, id)")
    db.execute("CREATE TABLE term_idf (term TEXT PRIMARY KEY, weight REAL NOT NULL) WITHOUT ROWID")
    db.executemany("INSERT INTO term_idf VALUES (?,?)", idf.items())
    db.execute("""CREATE TABLE vector_terms_index (
        scope TEXT, term TEXT, card INTEGER, weight REAL NOT NULL,
        PRIMARY KEY(scope, term, card)) WITHOUT ROWID""")
    db.execute("""CREATE VIRTUAL TABLE passages_fts USING fts5(
        id UNINDEXED, title, aliases, summary, tokenize="unicode61 tokenchars '_'")""")
    for card, title, aliases, summary, weights in documents:
        vector = sparse_vector(weights, idf)
        inserted = db.execute("INSERT INTO cards VALUES(?,?,?,?)", (
            card["id"], card["scope"], json.dumps(card, ensure_ascii=False), json.dumps(vector)))
        db.executemany("INSERT INTO vector_terms_index VALUES(?,?,?,?)",
                       ((card["scope"], term, inserted.lastrowid, weight) for term, weight in vector.items()))
        db.execute("INSERT INTO passages_fts VALUES(?,?,?,?)", (
            card["id"], " ".join(title), " ".join(aliases), " ".join(summary)))
    db.execute("INSERT INTO metadata VALUES(?,?)", (digest, json.dumps(idf)))


def indexed_digest(db):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metadata'").fetchone()
    row = db.execute("SELECT digest FROM metadata").fetchone() if exists else None
    return row[0] if row else None


def cache_path(directory):
    if directory is None:
        base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CACHE_HOME")
        checkout = hashlib.sha256(str(DATA_DIR).encode()).hexdigest()[:12]
        directory = Path(base or Path.home() / ".cache") / "ChatElectra" / checkout
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "knowledge-v1.sqlite3"


def ensure_index(db):
    cards, evidence, digest = read_catalog()
    if indexed_digest(db) != digest:
        # A second CLI starting concurrently either sees the old consistent
        # index or waits for the first writer and reuses its completed index.
        with db:
            db.execute("BEGIN IMMEDIATE")
            if indexed_digest(db) != digest:
                populate(db, cards, evidence, digest)
    return digest


def search(db, query, scope="lceda-pro", limit=5, mode="hybrid"):
    if not (1 <= limit <= 20) or not query.strip() or len(query) > 512:
        raise ValueError("查询需为 1–512 个字符，limit 为 1–20。")
    if mode not in ("lexical", "vector", "hybrid"):
        raise ValueError("未知检索模式。")
    if isinstance(scope,str) and scope.startswith("project:"):
        local = local_library.read_only()
        if local is not None:
            with closing(local), local:
                local.execute("BEGIN")
                return search_index(local,query,scope,limit,mode)
        return {"status":"no_evidence","mode":mode,"scope":scope,"hits":[]}
    return search_index(db,query,scope,limit,mode)


def cosine_scores(db, query_terms, scope):
    counts = Counter(vector_terms(query_terms))
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='vector_terms_index' AND type='table'").fetchone()
    if not indexed:
        # Existing 0.5.0 project libraries remain readable before their next import.
        idf = json.loads(db.execute("SELECT idf FROM metadata").fetchone()[0])
        query = sparse_vector(counts, idf)
        scores = {}
        for key, packed in db.execute("SELECT id,vector FROM cards WHERE scope=?", (scope,)):
            document = json.loads(packed)
            score = sum(weight * document.get(term, 0) for term, weight in query.items())
            if score:
                scores[key] = score
        return scores
    placeholders = ",".join("?" for _ in counts)
    idf = dict(db.execute(f"SELECT term,weight FROM term_idf WHERE term IN ({placeholders})", tuple(counts)))
    scores = Counter()
    for term, weight in sparse_vector(counts, idf).items():
        matching = db.execute("""SELECT c.id, v.weight FROM vector_terms_index v
            JOIN cards c ON c.rowid=v.card WHERE v.scope=? AND v.term=?""", (scope, term))
        for key, stored_weight in matching:
            scores[key] += weight * stored_weight
    return scores


def search_index(db, query, scope, limit, mode):
    empty = {"status": "no_evidence", "mode": mode, "scope": scope, "hits": []}
    query_terms = terms(query)
    if not query_terms:
        return empty
    cosine = cosine_scores(db, query_terms, scope)
    rankings = []
    if mode != "vector":
        expression = " OR ".join('"' + t + '"' for t in dict.fromkeys(query_terms))
        lexical = db.execute("""SELECT id FROM passages_fts WHERE passages_fts MATCH ?
            AND id IN (SELECT id FROM cards WHERE scope=?) ORDER BY bm25(passages_fts,0,3,2,1),id""",
            (expression, scope))
        rankings.append([key for (key,) in lexical])
    if mode != "lexical":
        rankings.append(sorted(cosine, key=lambda key: (-cosine[key], key)))
    scores = Counter()
    for ranking in rankings:
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + rank)
    hits = []
    for key in sorted(scores, key=lambda key: (-scores[key], key))[:limit]:
        card = show_index(db, key)
        hits.append({**card, "score": round(scores[key], 6), "cosine": round(cosine.get(key, 0), 5)})
    return {**empty, "status": "found" if hits else "no_evidence", "hits": hits}


def show(db, card_id):
    if card_id.startswith("project:"):
        local=local_library.read_only()
        if local is not None:
            with closing(local):
                return show_index(local,card_id)
        return {"status":"no_evidence","id":card_id}
    return show_index(db,card_id)


def show_index(db, card_id):
    row = db.execute("SELECT data FROM cards WHERE id=?", (card_id,)).fetchone()
    return json.loads(row[0]) if row else {"status": "no_evidence", "id": card_id}


def check_impedance(db, obs):
    if not isinstance(obs, dict):
        raise ValueError("observation 需要一个 JSON 对象。")
    card = show(db, "esp32s3.usb-impedance")
    rule = card["rule"]
    result = {"rule": rule, "scope": card["scope"], "citations": card["citations"]}
    def known(value):
        return isinstance(value, str) and value.strip().casefold() not in ("", "unknown")
    def positive(value):
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    device, interface = obs.get("device"), obs.get("interface")
    if known(device) and device.strip().upper().replace("-", "") != "ESP32S3":
        return {**result, "status": "inapplicable", "reason": "different-device"}
    if known(interface) and interface.strip().casefold() != "native-usb":
        return {**result, "status": "inapplicable", "reason": "different-interface"}
    missing = [key for key in ("device","interface","boardRevision","referenceLayer","solverReport")
               if not known(obs.get(key))]
    if obs.get("pairConfirmed") is not True:
        missing.append("pairConfirmed")
    nets = obs.get("pairNets")
    if not isinstance(nets, list) or len(nets) != 2 or not all(known(n) for n in nets) or nets[0].strip() == nets[1].strip():
        missing.append("pairNets")
    for field in ("dielectricHeightMm","dielectricDk","copperThicknessUm","traceWidthMm","pairGapMm","predictedOhm"):
        if not positive(obs.get(field)):
            missing.append(field)
    if missing:
        return {**result, "status":"unknown", "missing":missing}
    ohms = obs["predictedOhm"]
    status = "within_predicted_range" if rule["inclusiveMin"] <= ohms <= rule["inclusiveMax"] else "outside_predicted_range"
    return {**result, "status": status, "predictedOhm": ohms, "boardRevision": obs["boardRevision"],
            "solverReport":obs["solverReport"], "pairNets":nets}


def main():
    parser = argparse.ArgumentParser(description="ChatElectra 离线工程证据检索")
    parser.add_argument("--cache-dir", type=Path, help="SQLite 索引缓存目录")
    actions = parser.add_subparsers(dest="action", required=True)
    lookup = actions.add_parser("search")
    lookup.add_argument("query")
    lookup.add_argument("--scope", default="lceda-pro")
    lookup.add_argument("--limit", type=int, default=5)
    lookup.add_argument("--mode", choices=("lexical","vector","hybrid"), default="hybrid")
    actions.add_parser("show").add_argument("id")
    directory = actions.add_parser("scopes")
    directory.add_argument("--match", help="按板名、料号、标题或关键词筛选范围和卡片目录")
    directory.add_argument("--offset", type=int, default=0, help="从匹配内置卡的第几个索引开始，首项为 0")
    directory.add_argument("--limit", type=int, default=8, help="每页 1 至 20 张，默认 8")
    actions.add_parser("index")
    check = actions.add_parser("check")
    check.add_argument("rule", choices=["esp32s3.usb-impedance", "ti.ddr4-byte-skew"])
    check.add_argument("--input", required=True, help="观测 JSON 文件路径，或 - 从 stdin 读取")
    args = parser.parse_args()
    if args.action == "scopes":
        return list_scopes(args.match, args.offset, args.limit)
    with closing(sqlite3.connect(cache_path(args.cache_dir), timeout=15)) as db:
        digest = ensure_index(db)
        with db:
            db.execute("BEGIN")
            if args.action == "index":
                return {"status":"ready", "format": FORMAT, "catalogHash": digest,
                        "cards": db.execute("SELECT count(*) FROM cards").fetchone()[0]}
            if args.action == "show":
                return show(db, args.id)
            if args.action == "check":
                obs = json.load(sys.stdin) if args.input == "-" else json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
                if args.rule == "ti.ddr4-byte-skew":
                    return ddr4_skew.evaluate(show(db, args.rule), obs)
                return check_impedance(db, obs)
            return search(db, args.query, args.scope, args.limit, args.mode)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        print(json.dumps({"status":"error","reason":str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
