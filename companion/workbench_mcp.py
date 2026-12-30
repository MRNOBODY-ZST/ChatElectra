"""Named engineering actions for external harnesses, forwarded to official LCEDA MCP."""
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import workbench_pour
import workbench_refill
import workbench_native_scope
import kicad_zone_import
import write_receipts

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "extension/scripts"
TEXT = {"type":"string","minLength":1}
NUMBER = {"type":"number"}
PROTOCOLS = ("2024-11-05","2025-03-26","2025-06-18","2025-11-25")
BOX = {"type":"object","description":"PCB 绝对坐标窗口，单位 mil，可为负值。left < right 且 bottom < top，须包含两端。",
       "properties":{k:NUMBER for k in ("left","bottom","right","top")},
       "required":["left","bottom","right","top"],"additionalProperties":False}
PLAN = {"session":{**TEXT,"description":"list_visible_eda_sessions 确认的可见窗口。"},
        "boardId":{**TEXT,"description":"该窗口当前活动的源 PCB UUID。"},
        "layer":{"type":"integer","minimum":1,"description":"inspect_active_board 返回的未锁定信号层 ID，所有网共用此层。"},
        "bounds":BOX,
        "copyScope":{"type":"string","enum":["pcb-only","board-with-schematic"],"description":"单网需要保留原理图关联时，在预览和写入阶段都指定 board-with-schematic。默认 pcb-only。"},
        "nets":{"type":"array","minItems":1,"maxItems":3,"uniqueItems":True,"items":TEXT,
                "description":"1–3 个不同普通信号网的精确名称，每网一根飞线。排除差分和等长约束。"},
        "gridMil":{"type":"number","exclusiveMinimum":0,"description":"搜索网格步长，单位 mil，默认 10。"},
        "maxStates":{"type":"integer","minimum":1,"maximum":100000,"description":"每种网序的搜索状态预算，默认 20000。"}}
BINDING = None
REFILL = {"session":TEXT,"boardId":{**TEXT,"description":"当前活动的配对布线副本 PCB UUID。"},
          "sourceBoardId":{**TEXT,"description":"原始源 PCB UUID。"},
          "routeRequestId":{**TEXT,"description":"创建该副本时 apply_route_copy 使用的 requestId。"}}
NATIVE_REVIEW = {"session":TEXT,"boardId":TEXT,"jobId":TEXT,"baselineId":TEXT}
RECOVERY = "异常时先用原始源 PCB UUID 和本次 requestId 查 route_copy_receipt 并核对工程，勿换号重发。"
WRITE_OPERATIONS = {"apply_route_copy":None, "apply_route_copy_refill":"refill-route-copy",
                    "save_reviewed_native_route_copy":"save-reviewed-native-route"}


def descriptor(name, description, properties, optional=(), read_only=True, destructive=False):
    return {"name":name,"description":description,"inputSchema":{"type":"object","properties":properties,
            "required":[key for key in properties if key not in optional],"additionalProperties":False},
            "annotations":{"readOnlyHint":read_only,"destructiveHint":destructive}}


EDITOR_PROJECT = {"session":PLAN["session"],"projectId":TEXT}
EDITOR_BOARD = {"session":PLAN["session"],"boardId":PLAN["boardId"]}
BOOLEAN = {"type":"boolean"}
LAYER_ID = {"type":"integer","minimum":1}
FILTER_FIELDS = {"key":TEXT,"selectable":BOOLEAN,"visible":BOOLEAN}
TUNING_SETTINGS = {
    "type":"object","additionalProperties":False,
    "required":["corner","singleSide","gapMil","minAmplitudeMil"],
    "properties":{
        "corner":{"type":"string","enum":["line45","line90","arc90"]},"singleSide":BOOLEAN,
        "gapMil":{"type":"number","exclusiveMinimum":0,"description":"蛇形线相邻折返段的间距，单位 mil。"},
        "minAmplitudeMil":{"type":"number","exclusiveMinimum":0},
        "additionalLengthMil":{"type":"number","minimum":0},"targetLengthMil":{"type":"number","exclusiveMinimum":0}
    }
}
EDITOR_TOOLS = [
    descriptor("list_editor_pages","列出当前工程 PCB、原理图页和已打开的设计与预览标签，返回分屏顺序和实际焦点 active。可传 projectId 核对工程。",
               EDITOR_PROJECT,("projectId",)),
    descriptor("switch_editor_page","从 documentId、tabId、direction 中选一个。传 PCB 或图页 UUID 打开编辑画布，传标签 ID 激活已开页，或按分屏顺序循环切换并核对焦点。",
               {**EDITOR_PROJECT,"documentId":TEXT,"tabId":TEXT,"direction":{"type":"string","enum":["next","previous"]}},
               ("documentId","tabId","direction"),read_only=False),
    descriptor("open_pcb_preview","从当前活动 PCB 打开 2D 或 3D 预览并核对标签。用 switch_editor_page 传源板 documentId 返回编辑页。预览页就绪不代表模型已全部加载。",
               {**EDITOR_PROJECT,"boardId":PLAN["boardId"],"mode":{"type":"string","enum":["2d","3d"]}},read_only=False),
    descriptor("inspect_schematic_filters","从当前活动原理图页读取本窗口所有原理图页共用的选择过滤项及 selectable 状态。",
               {**EDITOR_PROJECT,"documentId":TEXT}),
    descriptor("set_schematic_filters","从当前活动原理图页按 key 设置选择过滤。影响本窗口所有原理图页，可能清空现有选区，返回实际过滤状态。",
               {**EDITOR_PROJECT,"documentId":TEXT,"filters":{"type":"array","minItems":1,"maxItems":17,"items":{
                   "type":"object","properties":{"key":TEXT,"selectable":BOOLEAN},"required":["key","selectable"],
                   "additionalProperties":False}}},read_only=False),
    descriptor("inspect_pcb_filters","读取当前 PCB 的对象过滤项，返回可操作的 key 及各项支持的 selectable、visible 状态。",EDITOR_BOARD),
    descriptor("set_pcb_filters","按 inspect_pcb_filters 返回的 key 修改对象过滤。每个 key 仅传一次，至少指定 selectable 或 visible。核对回读及关联变化。",
               {**EDITOR_BOARD,"filters":{"type":"array","minItems":1,"maxItems":35,"items":{
                   "type":"object","properties":FILTER_FIELDS,"required":["key"],"minProperties":2,
                   "additionalProperties":False}}},read_only=False),
    descriptor("set_pour_visibility","设置当前 PCB 的铺铜显示并回读过滤状态，不重铺、不改铜。",
               {**EDITOR_BOARD,"visible":BOOLEAN},read_only=False),
    descriptor("inspect_pcb_layers","读取当前 PCB 的活动层、各图层 ID 和可见状态。",EDITOR_BOARD),
    descriptor("set_pcb_layers","设置当前 PCB 的活动层或各层显隐并回读。activeLayerId 和 layers 至少给一项，层 ID 取自 inspect_pcb_layers，每层只传一次。",
               {**EDITOR_BOARD,"activeLayerId":LAYER_ID,"layers":{"type":"array","minItems":1,"items":{
                   "type":"object","properties":{"id":LAYER_ID,"visible":BOOLEAN},"required":["id","visible"],
                   "additionalProperties":False}}},("activeLayerId","layers"),read_only=False),
    descriptor("pcb_tuning","inspect 只读差分对、等长组与整网长度，可用 nets 补充网络。single、differential 进入单线或差分等长交互，settings 的附加长度和目标总长互斥。routeDifferential 启动差分布线。需在画布选线完成，cancel 退出当前交互，不撤销已完成的布线。",
               {**EDITOR_BOARD,"action":{"type":"string","enum":["inspect","single","differential","routeDifferential","cancel"]},
                "settings":TUNING_SETTINGS,"nets":{"type":"array","uniqueItems":True,"items":TEXT}},("settings","nets"),read_only=False),
    descriptor("list_editor_commands","按当前工程和活动文档 UUID 查询编辑器命令，支持关键字和分页。先核对可用状态、作用与确认要求。",
               {**EDITOR_PROJECT,"documentId":TEXT,"query":{**TEXT,"maxLength":128},
                "offset":{"type":"integer","minimum":0},"limit":{"type":"integer","minimum":1,"maximum":100}},
               ("query","offset","limit")),
    descriptor("run_editor_command","仅按 list_editor_commands 返回的 command 执行允许的按钮操作。需额外确认的本地编辑动作经授权后传同名 confirm。dispatched 仅表示已发送，请另行核对实际结果。",
               {**EDITOR_PROJECT,"documentId":TEXT,"command":TEXT,"confirm":TEXT},("confirm",),read_only=False,destructive=True),
]
EDITOR_ACTIONS = {tool["name"] for tool in EDITOR_TOOLS}


TOOLS = [
    descriptor("list_visible_eda_sessions","首次接入时列出当前存活的可见 EDA 窗口，返回 session、工程路径和标题。按用户指定的工程选择会话后，再调用 inspect_active_board。",{}),
    descriptor("create_local_project","用 0.8.0+ 插件在本机已有父目录创建 EPRJ3 工程及首块空白 Board。按返回路径用 open_local_project 打开可见窗口。同次插件激活内重试沿用 requestId，重启或结果未知时先查目录，避免重复创建。",
               {"session":TEXT,"folderPath":TEXT,"name":TEXT,"requestId":TEXT},read_only=False),
    descriptor("open_local_project","按已有本地 .eprj3 文件的绝对路径打开可见窗口，已打开时复用会话。用返回的 session 和 list_project_boards 复核工程 UUID。多个窗口匹配时先用 list_visible_eda_sessions 区分。",
               {"projectPath":TEXT},read_only=False),
    descriptor("create_project_board","用 0.8.0+ 插件在指定工程内新增空白配对 Board，返回 PCB、原理图、图页 UUID。用 open_project_board 显示新板。同次插件激活内沿用 requestId，结果未知或重启后先用 list_project_boards 查重。",
               {"session":TEXT,"projectId":TEXT,"requestId":TEXT},read_only=False),
    descriptor("list_project_boards","在选定的 0.7.0+ 插件会话中，从当前工程首页或画布枚举 Board、PCB、原理图及图页。可传 projectId 复核归属。",
               {"session":TEXT,"projectId":TEXT},("projectId",)),
    descriptor("open_project_board","用 0.7.0+ 插件按工程 UUID 和 PCB UUID 打开并激活目标标签，返回实际回读的文档。",
               {"session":TEXT,"projectId":TEXT,"boardId":TEXT},read_only=False),
    *EDITOR_TOOLS,
    descriptor("capture_board_view","用插件读取指定活动 PCB 当前渲染的图像。返回原生 MCP 图片和 PNG/JPEG 字节摘要，保持当前视口。",
               {"session":TEXT,"boardId":TEXT}),
    descriptor("locate_board_object","在活动 PCB 中定位图元、保留选区，只返回定位确认。省略 scaleRatio 时按图元边界适配，支持 0.6.1。0.7.0+ 可按指定倍率定点缩放并返回原生视口边界。要看画面可用 show_board_object。",
               {"session":TEXT,"boardId":TEXT,"id":TEXT,"scaleRatio":{"type":"number","exclusiveMinimum":0}},("scaleRatio",),read_only=False),
    descriptor("show_board_object","通过 0.7.0+ 插件把指定 PCB 的可见视口移到图元中心，保持选区，然后返回当前画布图像。scaleRatio 为宿主缩放值，可用 32 查看走线附近。",
               {"session":TEXT,"boardId":TEXT,"id":TEXT,"scaleRatio":{"type":"number","exclusiveMinimum":0}},read_only=False),
    descriptor("inspect_active_board","首次接入时用选定的 session 读取活动 PCB、工程 UUID、铜层、图元计数和桥接版本。已知板号时可传 boardId 核对当前活动板。",
               {"session":TEXT,"boardId":TEXT},("boardId",)),
    descriptor("preview_routes","只读规划活动源 PCB 上 1–3 个单层普通网，适用于未布双焊盘或受支持的等宽直线断口，不换层。用 mil 矩形限定搜索。仅 planned 返回可用于整组写入的 baselineId。遇 partial、blocked 或 unsupported 时查看原因并调整方案。",
               PLAN,("gridMil","maxStates","copyScope")),
    descriptor("apply_route_copy","经授权后原样沿用 preview_routes 的会话、源板、网、层、mil 窗口、选项及 baselineId。在工程内新增并保存布线副本，单网可连同原理图复制。源板或规则变化后重新预览。completed 后另核飞线与 DRC。" + RECOVERY,
               {**PLAN,"baselineId":TEXT,"requestId":TEXT},("gridMil","maxStates","copyScope"),False),
    descriptor("inspect_route_net","只读活动 PCB 的精确网名对应的铜几何和飞线，坐标为 mil。按各自 hasMore 分别把 geometry.nextCursor 传入 cursor、ratlines.nextCursor 传入 ratlineCursor。零飞线仍需核对连通与 DRC。",
               {"session":TEXT,"boardId":TEXT,"net":TEXT,"cursor":TEXT,"ratlineCursor":TEXT},("cursor","ratlineCursor")),
    descriptor("preview_route_copy_refill","用本机已保存的底层单网配对布线回执核实来源。在活动副本只读枚举物理层 2 的全部母区，返回 frames 和 baselineId。回执缺失时用源板与 routeRequestId 核查。",REFILL),
    descriptor("apply_route_copy_refill","沿用 preview_route_copy_refill 的输入和 baselineId，须授权 frames 中全部母区 ID。直接重铺并保存当前配对副本的整个底层 2。另用独立 requestId，保存后冷重开核查飞线、DRC 和新制造图。" + RECOVERY,
               {**REFILL,"frameIds":{"type":"array","items":TEXT,"minItems":1,"uniqueItems":True},"baselineId":TEXT,"requestId":TEXT},
               read_only=False,destructive=True),
    descriptor("inspect_locked_enclosure","核查活动 PCB 上异网锁铜能否封住两个焊盘之间的所有板内走线。返回各物理铜层的闭环见证、端点内外侧或证据不足的原因。",
               {"session":TEXT,"boardId":TEXT,"targetNet":TEXT,"guardNet":TEXT}),
    descriptor("review_pour_clearance","测量物理底层 2 的一整段直铜到指定异网铺铜的制造图边距。多网时传 additionalPourNets，结果是所有列名铺铜的并集净距。提供 session 时只读导出并新增本地证据目录，提供 captureId 时离线复算。二者只能给一个。返回 bounded 及 nm/mil 区间或 unknown 和原因。",
               {"boardId":TEXT,"traceId":TEXT,"traceNet":TEXT,"pourNet":TEXT,"session":TEXT,
                "additionalPourNets":{"type":"array","uniqueItems":True,"items":TEXT},
                "captureId":{"type":"string","pattern":"^[0-9a-f]{32}$"}},("session","captureId","additionalPourNets"),False),
    descriptor("preview_gap_pour_clearance","预览尚未布线的底层断口到当前异网铺铜的净距。给出一条实时飞线的两个等宽直线锚点 ID 以及全部底层铺铜网。session 模式从源 PCB 只读导出两份制造图并保存到本地；captureId 模式须传首次取得的 designSha256 复算。输出拟布直线到现状铺铜的净距区间。",
               {"boardId":TEXT,"net":TEXT,"startId":TEXT,"endId":TEXT,"pourNet":TEXT,"session":TEXT,
                "designSha256":{"type":"string","pattern":"^[0-9a-f]{64}$"},
                "additionalPourNets":{"type":"array","uniqueItems":True,"items":TEXT},
                "captureId":{"type":"string","pattern":"^[0-9a-f]{32}$"}},
               ("session","captureId","designSha256","additionalPourNets"),False),
    descriptor("inspect_placement_group","只读活动 PCB 上 1–32 个不同位号的 ID、锁定状态、绝对位姿和焊盘网名及位置。坐标用 mil，向右和向上为正，旋转用度。位号缺失或有重名时核对当前板。",
               {"session":TEXT,"boardId":TEXT,"refs":{"type":"array","items":TEXT,"uniqueItems":True,"minItems":1,"maxItems":32}}),
    descriptor("route_copy_receipt","按原始源 PCB UUID 和本次 requestId 离线只读查询本机的布线、重铺或原生保存回执。partial、failed、outcome-unknown 或 no-local-record 都不能排除已有副本，先核工程。相同请求重放只读已有记录。",
               {"boardId":TEXT,"requestId":TEXT}),
    descriptor("capture_native_route_baseline","原生 routeCopy 前只读活动源板，在本机写入基线文件。绑定工程、源板摘要、会话、计划使用的 routeRequestId、网与层。取得 baselineId 后保持源标签打开并沿用相同参数。",{
        "session":TEXT,"boardId":TEXT,"routeRequestId":TEXT,"nets":{"type":"array","items":TEXT,"minItems":1,"uniqueItems":True},
        "layers":{"type":"array","items":{"type":"integer","minimum":1},"minItems":1,"uniqueItems":True}},("layers",)),
    descriptor("review_native_route_copy","routeStatus 为 completed 且无部分结果后，用活动副本 UUID、jobId、baselineId 核整板变更。临时激活源板并尝试恢复副本，不保存。按 offset 和 limit 分页，仅用 in-scope 的 reviewId 申请保存。inspectTargetLine 可核单网目标直线与源板两根锚线。",{
        **NATIVE_REVIEW,"offset":{"type":"integer","minimum":0},"limit":{"type":"integer","minimum":1,"maximum":100},
        "inspectTargetLine":{"type":"boolean"}},("offset","limit","inspectTargetLine")),
    descriptor("save_reviewed_native_route_copy","沿用 review_native_route_copy 的活动副本、作业、基线与 in-scope 的 reviewId，使用独立 requestId。切换标签复核源板和副本的完整写集，核验通过才保存当前副本并回读。另查飞线和 DRC。" + RECOVERY,
               {**NATIVE_REVIEW,"reviewId":TEXT,"requestId":TEXT},read_only=False,destructive=True),
    descriptor("preview_kicad_zone_import","按本机 .kicad_pcb 绝对路径只读检查格式 4 的重复零铺铜区时间戳。列出网、层、多轮廓母区、原始字节位置和候选摘要。仅 ready 可准备副本。",
               {"sourcePath":TEXT}),
    descriptor("prepare_kicad_zone_copy","按预览的源 SHA-256 在独立 .kicad_pcb 绝对路径写入候选文件，保留源板。相同内容可复用，已有其他文件时另选路径。下一步在独立工程比较导入及实际重铺后的轮廓、飞线和完整 DRC。",
               {"sourcePath":TEXT,"outputPath":TEXT,"sourceSha256":{"type":"string","pattern":"^[0-9a-f]{64}$"}},
               read_only=False),
]


def string_flag(flag, value):
    # parseArgs treats a separate value like "-5V" as another option.
    return [flag + "=" + value] if value.startswith("-") else [flag, value]


def validate_editor_arguments(name, args, properties):
    # Some stdio clients skip schema validation. Keep tool inputs structured
    # before spawning the CLI. The plugin checks live capabilities and scope.
    for key, value in args.items():
        field = properties[key]
        if field["type"] == "string" and (not isinstance(value,str) or not value.strip() or
                ("enum" in field and value not in field["enum"]) or ("maxLength" in field and len(value)>field["maxLength"])):
            raise ValueError("invalid "+key)
        if field["type"] == "integer" and (type(value) is not int or not field["minimum"]<=value<=field.get("maximum",2**53-1)):
            raise ValueError("invalid "+key)
        if field["type"] == "boolean" and type(value) is not bool:
            raise ValueError("invalid "+key)
    if name=="switch_editor_page" and len({"documentId","tabId","direction"} & args.keys())!=1:
        raise ValueError("choose one of documentId, tabId or direction")
    if name=="run_editor_command" and "confirm" in args and args["confirm"]!=args["command"]:
        raise ValueError("confirm must match command")
    if name=="set_pcb_layers":
        layers=args.get("layers",[])
        if not isinstance(layers,list) or (not layers and ("layers" in args or "activeLayerId" not in args)):
            raise ValueError("specify activeLayerId or a nonempty layers list")
        seen=set()
        for layer in layers:
            if not isinstance(layer,dict) or set(layer)!={"id","visible"} or type(layer["id"]) is not int or \
                    not 1<=layer["id"]<=2**53-1 or layer["id"] in seen or type(layer["visible"]) is not bool:
                raise ValueError("expected distinct layer ids and boolean visibility")
            seen.add(layer["id"])
    if name in ("set_pcb_filters","set_schematic_filters"):
        filters=args["filters"]
        keys=properties["filters"]["items"]["properties"].keys()
        if not isinstance(filters,list) or not 1<=len(filters)<=properties["filters"]["maxItems"]:
            raise ValueError("invalid filters")
        seen=set()
        for item in filters:
            if not isinstance(item,dict) or item.keys()-keys or len(item)<2 or not isinstance(item.get("key"),str) or \
                    not item["key"].strip() or item["key"] in seen or any(type(v) is not bool for k,v in item.items() if k!="key"):
                raise ValueError("expected distinct filter keys and boolean values")
            seen.add(item["key"])
    if name=="pcb_tuning" and "nets" in args:
        nets=args["nets"]
        if args["action"]!="inspect" or not isinstance(nets,list) or not all(isinstance(n,str) and n.strip() for n in nets) or len(set(nets))!=len(nets):
            raise ValueError("nets requires an inspect action and distinct net names")
    if name=="pcb_tuning" and "settings" in args:
        settings=args["settings"]
        fields=TUNING_SETTINGS["properties"]
        if args["action"] not in ("single","differential") or not isinstance(settings,dict) or set(settings)-set(fields) or \
                set(TUNING_SETTINGS["required"])-set(settings) or settings["corner"] not in fields["corner"]["enum"] or \
                type(settings["singleSide"]) is not bool or {"additionalLengthMil","targetLengthMil"}<=settings.keys():
            raise ValueError("invalid tuning settings")
        for key in settings.keys()-{"corner","singleSide"}:
            value=settings[key]
            if type(value) not in (int,float) or not 0<=value<=sys.float_info.max or (value==0 and key!="additionalLengthMil"):
                raise ValueError("invalid "+key)


def call_action(name, args):
    if not isinstance(args,dict):
        raise ValueError("arguments must be an object")
    tool = next((v for v in TOOLS if v["name"]==name),None)
    if tool is None:
        raise ValueError("unknown action")
    schema=tool["inputSchema"]
    if set(args)-set(schema["properties"]) or set(schema["required"])-set(args):
        raise ValueError("missing or unexpected arguments")
    if name in ("preview_kicad_zone_import","prepare_kicad_zone_copy"):
        if BINDING:
            raise ValueError("file access is outside the bound test fixture")
        if not all(isinstance(v,str) and v.strip() for v in args.values()):
            raise ValueError("expected nonempty paths and source fingerprint")
        return kicad_zone_import.prepare(args["sourcePath"],args.get("outputPath"),args.get("sourceSha256"))
    if name in EDITOR_ACTIONS:
        if BINDING:
            raise ValueError("editor controls are outside the bound test fixture")
        validate_editor_arguments(name,args,schema["properties"])
    if BINDING and name in ("list_visible_eda_sessions","list_project_boards","create_local_project","create_project_board","open_local_project"):
        raise ValueError("desktop or project discovery is outside the bound test fixture")
    for field in ("session","projectId","boardId","id","sourceBoardId","routeRequestId","baselineId","requestId","jobId","reviewId","net","cursor","ratlineCursor","folderPath","projectPath","name"):
        if field in args and not (isinstance(args[field],str) and args[field].strip()):
            raise ValueError("expected nonempty text for "+field)
    if BINDING and name=="inspect_active_board" and "boardId" not in args:
        args={**args,"boardId":BINDING["boardId"]}
    if BINDING and (("session" in args and args["session"]!=BINDING["session"]) or args["boardId"] not in BINDING["boards"]):
        raise ValueError("outside the test session")
    if name=="route_copy_receipt":
        return write_receipts.status(args["boardId"],args["requestId"])
    native_actions={"capture_native_route_baseline":"capture","review_native_route_copy":"review","save_reviewed_native_route_copy":"save"}
    if name in native_actions:
        if BINDING:
            raise ValueError("native routing is outside the bound deterministic fixture")
        return workbench_native_scope.run(native_actions[name],args)
    if name in ("preview_route_copy_refill","apply_route_copy_refill"):
        if BINDING and (args["sourceBoardId"]!=BINDING["boardId"] or BINDING.get("copyScope")!="board-with-schematic"):
            raise ValueError("outside the test copy scope")
        return workbench_refill.run(args,apply=name=="apply_route_copy_refill")
    if name=="review_pour_clearance":
        return workbench_pour.run(args)
    if name=="preview_gap_pour_clearance":
        return workbench_pour.run(args,gap=True)
    if name=="list_visible_eda_sessions":
        command=["node",str(CLI/"list-visible-eda-sessions.mjs")]
        input_json=None
    elif name in EDITOR_ACTIONS or name in ("list_project_boards","open_project_board","capture_board_view","locate_board_object","show_board_object","create_local_project","create_project_board","open_local_project"):
        if "scaleRatio" in args:
            scale=args["scaleRatio"]
            if type(scale) not in (int,float) or not 0<scale<=sys.float_info.max:
                raise ValueError("scaleRatio must be a finite positive host zoom value")
        command=["node",str(CLI/"board-view.mjs"),name]
        input_json=json.dumps(args)
    elif name=="inspect_active_board":
        command=["node",str(CLI/"inspect-active-board.mjs")]
        input_json=json.dumps(args)
    elif name=="inspect_placement_group":
        refs=args["refs"]
        if not isinstance(refs,list) or not 1<=len(refs)<=32 or not all(isinstance(r,str) and r.strip() for r in refs) or len(set(refs))!=len(refs):
            raise ValueError("expected 1–32 distinct designators")
        command=["node",str(CLI/"inspect-placement-group.mjs")]
        input_json=json.dumps(args)
    elif name=="inspect_locked_enclosure":
        nets = [args["targetNet"], args["guardNet"]]
        if not all(isinstance(net,str) and net.strip() and net.strip()==net for net in nets) or nets[0]==nets[1]:
            raise ValueError("Expected two distinct, nonempty net names")
        command=["node",str(CLI/"inspect-locked-enclosure.mjs")]
        input_json=json.dumps(args)
    elif name=="inspect_route_net":
        command=["node",str(CLI/"inspect-route-net.mjs")]
        input_json=json.dumps(args)
    else:
        nets=args["nets"]
        if not isinstance(nets,list) or not 1<=len(nets)<=3 or not all(isinstance(n,str) and n.strip() for n in nets) or len(set(nets))!=len(nets):
            raise ValueError("expected 1–3 distinct net names")
        scope=args.get("copyScope","pcb-only")
        if scope not in ("pcb-only","board-with-schematic") or (scope=="board-with-schematic" and len(nets)!=1):
            raise ValueError("board-with-schematic is available for one net only. Otherwise use pcb-only.")
        if BINDING and scope!=BINDING.get("copyScope","pcb-only"):
            raise ValueError("outside the test copy scope")
        if "copyScope" in args and scope=="pcb-only":
            args={key:value for key,value in args.items() if key!="copyScope"}
        if not isinstance(args["bounds"],dict) or set(args["bounds"])!=set(BOX["properties"]):
            raise ValueError("invalid bounds")
        left,bottom,right,top = [args["bounds"][k] for k in ("left","bottom","right","top")]
        values=[left,bottom,right,top,args.get("gridMil",10)]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in values) or not (left<right and bottom<top and values[-1]>0):
            raise ValueError("expected finite positive-area bounds and positive gridMil")
        if type(args["layer"]) is not int or args["layer"]<1 or type(args.get("maxStates",20000)) is not int or not 1<=args.get("maxStates",20000)<=100000:
            raise ValueError("unexpected layer or search budget")
        command=["node",str(CLI/("plan-selected-net.mjs" if len(nets)==1 else "multi-net.mjs")),
                 *string_flag("--session",args["session"]),*string_flag("--board",args["boardId"]),"--layer",str(args["layer"]),
                 "--bounds="+",".join(str(v) for v in (left,bottom,right,top))]
        for net in nets:
            command.extend(string_flag("--net",net))
        for field,flag in (("gridMil","--grid-mil"),("maxStates","--max-states"),("copyScope","--copy-scope")):
            if field in args: command.extend([flag,str(args[field])])
        if BINDING and any(args[k]!=BINDING[k] for k in ("nets","layer","bounds")):
            raise ValueError("outside the test request")
        if name=="apply_route_copy":
            if not isinstance(args["baselineId"],str) or not re.fullmatch(r"[0-9a-f]{64}",args["baselineId"]):
                raise ValueError("expected a preview baselineId")
            command.extend(["--apply","--baseline",args["baselineId"],*string_flag("--request-id",args["requestId"])])
        input_json=None

    def execute():
        proc=subprocess.run(command,cwd=ROOT,input=input_json,capture_output=True,text=True,encoding="utf8",timeout=240,
                            env={**os.environ,"CHATELECTRA_PYTHON":sys.executable})
        if proc.returncode and not proc.stdout.strip():
            raise ValueError(proc.stderr.strip() or f"child exited {proc.returncode}")
        result=json.loads(proc.stdout)
        if not proc.returncode:
            return result
        reason=f"child exited {proc.returncode}"
        if name=="apply_route_copy":
            # Both planner CLIs emit structured non-success receipts on exit 2.
            if isinstance(result,dict) and result.get("state") in ("partial","failed"):
                return result
            return write_receipts.unconfirmed(args["boardId"],args["requestId"],result,reason)
        return {"status":"error","reason":reason,"hostReceipt":result}

    result=write_receipts.dispatch(args,execute) if name=="apply_route_copy" else execute()
    if name=="apply_route_copy" and BINDING and write_receipts.named(result.get("copyId")):
        BINDING["boards"].add(result["copyId"])
    return result


def evaluation_event(fields):
    if BINDING and BINDING.get("traceFile"):
        with Path(BINDING["traceFile"]).open("a",encoding="utf8") as out:
            print(json.dumps(fields,ensure_ascii=False),file=out)


def action_failed(name, data):
    if name=="route_copy_receipt":
        return False  # A successful lookup can describe an unsuccessful write.
    if name in WRITE_OPERATIONS:
        return data.get("operation")!=WRITE_OPERATIONS[name] or not write_receipts.completed(data)
    if name=="capture_native_route_baseline":
        return data.get("status")!="captured" or not workbench_native_scope.key(data.get("baselineId"))
    return data.get("status")=="error" or data.get("ok") is False


def serve():
    for line in sys.stdin:
        try:
            request=json.loads(line)
        except ValueError:
            print(json.dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"invalid JSON"}}),flush=True)
            continue
        if not isinstance(request,dict) or "id" not in request:
            continue
        reply={"jsonrpc":"2.0","id":request["id"]}
        method=request.get("method")
        params=request.get("params",{})
        if method in ("initialize","tools/call") and not isinstance(params,dict):
            reply["error"]={"code":-32602,"message":"params must be an object"}
            print(json.dumps(reply),flush=True)
            continue
        if method=="initialize":
            proposed=params.get("protocolVersion")
            version=proposed if proposed in PROTOCOLS else "2025-06-18"
            reply["result"]={"protocolVersion":version,"serverInfo":{"name":"chatelectra-workbench","version":"1.13.0"},
                             "capabilities":{"tools":{}}}
        elif method=="ping":reply["result"]={}
        elif method=="tools/list":reply["result"]={"tools":TOOLS}
        elif method=="tools/call":
            evaluation_event({"tool":params.get("name"),"event":"started","args":params.get("arguments")})
            try:
                data=call_action(params["name"],params.get("arguments",{}))
                if not isinstance(data,dict):
                    raise ValueError("expected a structured action result")
                failed=action_failed(params["name"],data)
                screenshot=not failed and params["name"] in ("capture_board_view","show_board_object")
                evaluation_event({"tool":params.get("name"),"event":"returned","args":params.get("arguments"),
                                  "status":data.get("status") or data.get("state"),"reason":data.get("reason"),"copyId":data.get("copyId"),
                                  **({"imageSha256":data["sha256"],"imageBytes":data["byteLength"],"boardId":data["boardId"]}
                                     if screenshot else {})})
                image=data["image"] if screenshot else None
                if screenshot:
                    data={k:v for k,v in data.items() if k!="image"}
                content=[{"type":"text","text":json.dumps(data,ensure_ascii=False)}]
                if image is not None:
                    content.append(image)
                reply["result"]={"content":content}
                if failed:
                    reply["result"]["isError"]=True
            except (KeyError,ValueError,TypeError,OverflowError,OSError,sqlite3.Error,subprocess.TimeoutExpired) as exc:
                evaluation_event({"tool":params.get("name"),"event":"failed","reason":str(exc)[:500]})
                reply["result"]={"isError":True,"content":[{"type":"text","text":str(exc)}]}
        else:
            reply["error"]={"code":-32601,"message":"method not found"}
        print(json.dumps(reply,ensure_ascii=False),flush=True)


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf8"); sys.stdin.reconfigure(encoding="utf8")
    if len(sys.argv)==3 and sys.argv[1]=="--bind-fixture":
        BINDING=json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
        BINDING["boards"]={BINDING["boardId"]}
    elif len(sys.argv)!=1:
        raise SystemExit("use without arguments for the project service")
    serve()
