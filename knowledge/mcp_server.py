"""Expose the offline ChatElectra knowledge pack via MCP stdio."""
from contextlib import closing
import json
import sqlite3
import sys
import local_library
import ddr4_skew

from kb import cache_path, check_impedance, ensure_index, list_scopes, search, show


PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def object_schema(properties, required=()):
    return {"type":"object", "properties":properties, "required":list(required), "additionalProperties":False}


def string(description):
    return {"type":"string", "description":description}


OBSERVATION_FIELDS = {
    "device":string("已确认的控制器料号"), "interface":string("native-usb 表示该控制器的原生 USB"),
    "pairConfirmed":{"type":"boolean","description":"仅在从本版引脚与网络核实后填 true"},
    "pairNets":{"type":"array","items":{"type":"string"},"minItems":2,"maxItems":2,"uniqueItems":True},
    "boardRevision":string("固定板版或哈希，排除 latest、HEAD 等浮动别名"), "referenceLayer":string("当前对参考的平面"),
    "solverReport":string("同版场求解报告标识"),
    **{key:{"type":"number","description":label,"exclusiveMinimum":0} for key,label in (
        ("dielectricHeightMm","至参考层介质厚度 mm"), ("dielectricDk","该介质的相对介电常数"),
        ("copperThicknessUm","成品铜厚 μm"), ("traceWidthMm","单根线宽 mm"),
        ("pairGapMm","两线边缘间距 mm"), ("predictedOhm","报告给出的差分阻抗 Ω"))},
}
TOOLS = {
    "kb_search": ("离线检索，默认 lceda-pro。核对 hits 的适用条件和引用。no_evidence 时先核 scope，勿套用其他型号。", object_schema({
        "query": {**string("中文、英文或精确标识符"),"minLength":1,"maxLength":512},
        "scope":string("通过 kb_scopes 获取范围"), "limit":{"type":"integer","minimum":1,"maximum":20},
        "mode":{"type":"string","enum":["lexical","vector","hybrid"]}}, ["query"])),
    "kb_show": ("已知 ID 时直接取原卡与引用。未命中返回 no_evidence，可用 kb_scopes 查 ID。", object_schema({"id":string("知识卡 ID")}, ["id"])),
    "kb_pdf_page": ("仅读已导入 project: 文档的物理页文本，页码从 1 开始。每次最多 8000 字符，按 nextOffset 续读至 null。核图需查原页。", object_schema({
        "scope": string("引用中的 project:<名称>"), "document": string("文档 ID"),
        "sha256": string("原 PDF 文件 SHA-256"), "page": {"type":"integer","minimum":1},
        "offset": {"type":"integer","minimum":0}}, ["scope","document","sha256","page"])),
    "kb_scopes": ("空参列目录。填 match 按板名、料号或主题找卡，分页需相同 match。matchingCards 含可直接 kb_show 的 ID。"
                  "本机导入的文档按当前标题、文档 ID 和工程范围匹配。用 scopes 中的 project: 范围调用 kb_search。", object_schema({
        "match": {**string("目录筛选词，例如 TinyFPGA 或 KEY1"), "minLength":1, "maxLength":128},
        "offset": {"type":"integer", "minimum":0, "description":"按同一 match 使用上一页的 nextOffset"},
        "limit": {"type":"integer", "minimum":1, "maximum":20, "description":"有 match 时内置卡片每页数量，默认 8"}})
                  | {"if":{"required":["match"]}, "else":{"properties":{"offset":{"const":0}, "limit":{"const":8}}}}),
    "kb_check_impedance": ("仅比较 ESP32-S3 原生 USB 同版场求解预测和厂商范围。缺证据返回 unknown 和 missing，型号或接口不符返回 inapplicable。未计算阻抗或验证实板。",
                           object_schema({"observation":object_schema(OBSERVATION_FIELDS)}, ["observation"])),
    "kb_check_ddr4_skew": ("按 TI SPRACU1A DRS37 复核已确认 DDR4 字节的八条偏斜。rule.inclusiveMaxAbsPs 为原厂允许上限，reportedPeak 为本报告的实录峰值。缺少引脚、板版或配对参考时返回 unknown。",
                           object_schema({"observation": ddr4_skew.SCHEMA}, ["observation"])),
}


def tool_list():
    return [{"name":name, "description":description, "inputSchema":schema,
             "annotations":{"readOnlyHint":True, "destructiveHint":False, "openWorldHint":False}}
            for name, (description, schema) in TOOLS.items()]


def invoke(db, name, args):
    schema = TOOLS[name][1]
    if not isinstance(args, dict) or args.keys() - schema["properties"].keys() or not set(schema["required"]) <= args.keys():
        raise ValueError("工具字段或必需字段不匹配。")
    if name == "kb_scopes":
        if "match" in args and args["match"] is None:
            raise ValueError("match 需要文本。")
        return list_scopes(**args)
    if name == "kb_show":
        if not isinstance(args["id"], str):
            raise ValueError("id 需要字符串。")
        return show(db, args["id"])
    if name == "kb_pdf_page":
        if not all(isinstance(args[key], str) for key in ("scope", "document", "sha256")):
            raise ValueError("scope、document 和 sha256 需要字符串。")
        page, offset = args["page"], args.get("offset", 0)
        if type(page) is not int or page < 1 or type(offset) is not int or offset < 0:
            raise ValueError("page 从 1 开始，offset 从 0 开始，均为整数。")
        result = local_library.source(args["scope"], args["document"], args["sha256"], page=page)
        text = result["text"]
        if offset > len(text):
            raise ValueError("offset 超出所选页的文本。")
        end = min(offset + 8000, len(text))
        return {**result, "offset":offset, "nextOffset":end if end < len(text) else None,
                "totalCharacters":len(text), "text":text[offset:end]}
    if name == "kb_check_impedance":
        obs = args["observation"]
        if not isinstance(obs, dict) or obs.keys() - OBSERVATION_FIELDS.keys():
            raise ValueError("observation 需要已知的工程观测字段。")
        return check_impedance(db, obs)
    if name == "kb_check_ddr4_skew":
        return ddr4_skew.evaluate(show(db, "ti.ddr4-byte-skew"), args["observation"])
    if any(not isinstance(value, str) for key, value in args.items() if key != "limit") or type(args.get("limit",5)) is not int:
        raise ValueError("query、scope 与 mode 应是文本，limit 应是整数。")
    return search(db, **args)


def error(identifier, code, message):
    return {"jsonrpc":"2.0", "id":identifier, "error":{"code":code,"message":message}}


def dispatch(db, request):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return error(None, -32600, "Invalid Request")
    if "id" not in request:
        return None
    identifier, method = request["id"], request["method"]
    if type(identifier) not in (int, str):
        return error(None, -32600, "Invalid request id")
    params = request.get("params", {})
    if not isinstance(params, dict):
        return error(identifier, -32602, "Expected object params")
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {"protocolVersion":requested if requested in PROTOCOLS else PROTOCOLS[0],
                  "capabilities":{"tools":{"listChanged":False}}, "serverInfo":{"name":"chatelectra-knowledge","version":"1.0.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools":tool_list()}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            return error(identifier, -32602, "Unknown tool")
        try:
            ensure_index(db)
            with db:
                db.execute("BEGIN")
                payload = invoke(db, name, params.get("arguments", {}))
            result = {"content":[{"type":"text", "text":json.dumps(payload, ensure_ascii=False, separators=(",",":"))}]}
        except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
            result = {"isError":True,"content":[{"type":"text","text":str(exc)}]}
    else:
        return error(identifier, -32601, "Method not found")
    return {"jsonrpc":"2.0", "id":identifier, "result":result}


def serve():
    # The server reads only the distributed knowledge pack. The persistent
    # derived index is the only write. A read-only host may use RAM instead.
    try:
        db = sqlite3.connect(cache_path(None), timeout=15)
        try:
            ensure_index(db)
        except Exception:
            db.close()
            raise
    except (PermissionError, sqlite3.OperationalError):
        db = sqlite3.connect(":memory:")
        ensure_index(db)
    with closing(db):
        for line in sys.stdin.buffer:
            try:
                request = json.loads(line)
                response = dispatch(db, request)
            except (UnicodeError, ValueError, RecursionError):
                response = error(None, -32700, "Parse error")
            if response is not None:
                packet = json.dumps(response, ensure_ascii=False, separators=(",",":")) + "\n"
                sys.stdout.buffer.write(packet.encode("utf-8"))
                sys.stdout.buffer.flush()


if __name__ == "__main__":
    serve()
