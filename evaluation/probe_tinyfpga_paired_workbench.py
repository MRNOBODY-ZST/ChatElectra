"""Reopen and verify a normal Workbench paired-board route in the frozen TinyFPGA PCB-only import."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

from holdout import ROOT, MANIFEST, digest, get_board, inspect_kicad
from import_live import hidden, import_project
from probe_keygle import snapshot
from probe_whole_board_copy import owner, read_pages


def node(work, entry, arguments):
    cfg = work / "tinyfpga-args.json"
    cfg.write_text(json.dumps(arguments), encoding="utf8")
    cmd = subprocess.run(
        ["node", str(ROOT / entry), str(cfg)],
        cwd=ROOT.parent,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=180,
    )
    if cmd.returncode:
        raise RuntimeError((cmd.stderr or cmd.stdout)[-1400:].replace(str(work), "<temporary>"))
    return json.loads(cmd.stdout)


def mcp(work, name, arguments):
    calls = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "chatelectra-native-trial", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
    ]
    frames = "".join(json.dumps({"jsonrpc": "2.0", **frame}) + "\n" for frame in calls)
    call = subprocess.run(
        [sys.executable, "-X", "utf8", str(ROOT.parent / "companion/workbench_mcp.py")],
        input=frames,
        cwd=work,
        capture_output=True,
        encoding="utf8",
        timeout=260,
        check=True,
        env={**os.environ, "CHATELECTRA_RECEIPT_DB": str(work / "receipts.sqlite3")},
    )
    replies = [json.loads(row) for row in call.stdout.splitlines()]
    if (
        [reply["id"] for reply in replies] != [1, 2, 3]
        or replies[0]["result"]["protocolVersion"] != "2025-06-18"
        or name not in [tool["name"] for tool in replies[1]["result"]["tools"]]
    ):
        raise ValueError("Workbench handshake or tool discovery failed")
    reply = replies[2]
    if reply.get("error") or reply["result"].get("isError"):
        raise ValueError("Workbench call did not execute: " + str(reply)[:1500])
    return json.loads(reply["result"]["content"][0]["text"])


def compact(host):
    return {
        key: host[key]
        for key in (
            "boardId",
            "recordHashes",
            "lines",
            "ruleHash",
            "drc",
            "rats",
            "ratlineCalculation",
            "projectLinks",
            "normalizedRecordSha256",
        )
    }


def trial(work, cache, report):
    board = next(b for b in MANIFEST["boards"] if b["id"] == "tinyfpga-bx")
    frozen = next(
        b
        for b in json.loads((ROOT / "holdout-native-import.json").read_bytes())["boards"]
        if b["id"] == board["id"]
    )
    original = get_board(board, cache, False)
    masked = inspect_kicad(original, "LED")[2].encode()
    if digest(masked) != frozen["maskedSha256"] or digest(original) != board["sourceSha256"]:
        raise ValueError("TinyFPGA bytes differ from the frozen board and mask")
    report.update(
        sourceSha256=digest(original),
        maskedSha256=digest(masked),
        importedFile=board["path"],
        upstreamRevision=board["revision"],
        originalSchematicImported=False,
    )
    seed = json.loads(
        subprocess.check_output(
            [
                "node",
                str(ROOT.parent / "extension/scripts/routing-benchmark.mjs"),
                "--export",
                str(work / "seed"),
            ],
            encoding="utf8",
        )
    )
    for key, data in (("original", original), ("before", masked)):
        report["phase"] = "prepare-" + key
        with hidden(Path(seed["projectPath"])) as converter:
            project = import_project(work, converter, work / key, data, ".kicad_pcb")
        with hidden(project) as session:
            prepared = node(
                work,
                "native_baseline.mjs",
                {
                    "directory": str(work),
                    "session": session,
                    "net": "LED",
                    "layer": 1,
                    "mode": "R1-deterministic",
                    "preparedHierarchyOnly": True,
                },
            )
            report[key + "Adapter"] = prepared
            if prepared.get("status") != "prepared":
                raise ValueError("Could not prepare imported Board hierarchy: " + str(prepared)[:800])
            pcb = prepared["sourceBoardId"]
        stage = compact(snapshot(work, project, ["LED"], pcb))
        report[key] = stage
        report[key + "Pages"] = read_pages(work, project, owner(stage["projectLinks"]), adapter_pages=True)
    led_rats = [rat for rat in stage["rats"] if rat["net"] == "LED"]
    if len(led_rats) != 1 or stage["ratlineCalculation"] != "active":
        raise ValueError("Expected one active LED gap on masked source")
    r = led_rats[0]
    a, b = r["start"], r["end"]
    bounds = {
        "left": min(a["x"], b["x"]) - 50,
        "right": max(a["x"], b["x"]) + 50,
        "bottom": min(a["y"], b["y"]) - 50,
        "top": max(a["y"], b["y"]) + 50,
    }
    with hidden(project) as session:
        report["phase"] = "preview"
        live = compact(
            node(
                work,
                "keygle-snapshot.mjs",
                {"work": str(work), "session": session, "nets": ["LED"], "wantedBoardId": pcb},
            )
        )
        if live["normalizedRecordSha256"] != stage["normalizedRecordSha256"] or live["rats"] != stage["rats"]:
            raise ValueError("Prepared source changed before preview")
        query = {
            "session": session,
            "boardId": pcb,
            "nets": ["LED"],
            "layer": 1,
            "copyScope": "board-with-schematic",
            "bounds": bounds,
        }
        report["query"] = query
        plan = report["preview"] = mcp(work, "preview_routes", query)
        if plan.get("status") != "planned" or plan.get("copyScope") != query["copyScope"]:
            raise ValueError("Scoped preview rejected: " + str(plan.get("reason", plan.get("status"))))
        write = report["applyRequest"] = {
            **query,
            "baselineId": plan["baselineId"],
            "requestId": "tinyfpga-paired-" + uuid4().hex,
        }
        report["phase"] = "apply"
        receipt = report["write"] = mcp(work, "apply_route_copy", write)
    report["phase"] = "reopen-source"
    source = report["source"] = compact(snapshot(work, project, ["LED"], pcb))
    report["sourcePages"] = read_pages(work, project, owner(source["projectLinks"]), adapter_pages=True)
    report["persistentReceipt"] = mcp(
        work, "route_copy_receipt", {"boardId": pcb, "requestId": write["requestId"]}
    )
    report["persistentReceiptMatches"] = receipt == report["persistentReceipt"]
    if not receipt.get("saved") or not receipt.get("copyId") or receipt["copyId"] == pcb:
        raise ValueError("Paired copy not saved: " + str(receipt.get("error", receipt.get("state"))))
    report["phase"] = "reopen-copy"
    copy = report["copy"] = compact(snapshot(work, project, ["LED"], receipt["copyId"]))
    report["copyPages"] = read_pages(work, project, owner(copy["projectLinks"]), adapter_pages=True)
    report["phase"] = "offline-review"
    from tinyfpga_pair_acceptance import review

    if digest(get_board(board, cache, False)) != report["sourceSha256"]:
        raise ValueError("Frozen input changed")
    result = report["acceptance"] = review(report, frozen["targetCopperDiff"]["removedGeometryMil"][0])
    report.update(
        status="passed" if result["accepted"] and report["persistentReceiptMatches"] else "failed-acceptance",
        phase="completed",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "ChatElectra" / "holdout-v1",
    )
    args = parser.parse_args()
    if args.report.exists():
        raise FileExistsError(args.report)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "status": "incomplete",
        "runnerRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    }
    try:
        with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as temp:
            trial(Path(temp), args.cache, report)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        ImportError,
        subprocess.SubprocessError,
    ) as err:
        report["reason"] = str(err)
    with args.report.open("x", encoding="utf8", newline="\n") as out:
        out.write(json.dumps(report, separators=(",", ":"), ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {key: report[key] for key in ("phase", "status", "reason") if key in report}, ensure_ascii=True
        )
    )
    raise SystemExit(report["status"] != "passed")
