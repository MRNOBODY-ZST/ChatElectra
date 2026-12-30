"""Write one shareable checkpoint from reviewed JSON. Read-only Git checks, no EDA or private-run scan."""

import argparse
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import tempfile

if __package__:
    from .skill_transfer import EXAMPLE_TRANSFER, PRIVATE, blob, check_transfer, digest, require, validate_rows
else:
    from skill_transfer import EXAMPLE_TRANSFER, PRIVATE, blob, check_transfer, digest, require, validate_rows


EXAMPLE = {
    "run_id": "demo-01", "round": 1, "case_id": "T0001", "family_id": "oh-00-family",
    "source_id": "OH-00", "track": "S", "level": "L0", "revision": "v00",
    "status": "paused", "stage": "brief", "updated_utc": "2026-01-01T00:00:00Z",
    "repo_commit": "0" * 40,
    "environment": {"model": "unknown", "eda": "unknown", "skills": "与上述提交一致"},
    "batch": {"id": "pilot-01", "minutes_limit": 120, "minutes_used": 5,
              "cases_limit": 3, "cases_started": 1, "other_limits": "不调用额外付费服务"},
    "scores": {"first": None, "revised": None},
    "input_sha256": None, "output_sha256": None,
    "checks": "示例，仅确认题面，未作图", "risks": "尚未核实负载范围",
    "pending_write": False, "resume_requires": "需另行交接已授权的原始题面",
    "next_action": "核对题面及器件数据表，计算限流电阻的功耗上限",
    "transfer": EXAMPLE_TRANSFER,
    "skill": {"name": "design-power-supply", "decision": "pending",
              "condition": "限流支路", "evidence": "尚无跨板验证",
              "tradeoff": "未知", "counterexample": "待查", "next_test": "换另一板族复算"},
}

# eaa3cc9 preserved T0022's newer online stop point outside the generated
# pointer. Accept only that exact historical pair, never a free-form override.
def matches_handoff(prior, text):
    return (render(prior)[Path("training/progress/NEXT.md")] == text
            or (digest(text) == "244287470a56725f6fbff114e1bd1f6d0f4be947c2fd55040963026579267426"
                and digest(next(iter(render(prior).values()))) ==
                "770b68ad7ac2d0ade23bb166a907c094c7e4b68b10e9281fdd7b39c089643c7d"))


def fields(value, template, key="record"):
    """Only allow known fields. Keep every prose field short, plain and single-line."""
    if isinstance(template, dict):
        require(isinstance(value, dict) and value.keys() == template.keys(), key)
        for name, expected in template.items():
            fields(value[name], expected, key + "." + name)
    elif isinstance(template, str):
        require(isinstance(value, str) and 0 < len(value) <= 600 and value == value.strip()
                and value.isprintable() and "](" not in value and not PRIVATE.search(value), key)


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def validate(data):
    # Read pre-transfer checkpoints byte-for-byte. New writes are gated in record().
    require(isinstance(data, dict), "record")
    fields(data, EXAMPLE if "transfer" in data else {k: v for k, v in EXAMPLE.items() if k != "transfer"})
    if "transfer" in data:
        validate_rows(data["transfer"], data["skill"]["decision"])
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", data["run_id"]), "run_id")
    require(type(data["round"]) is int and data["round"] > 0, "round")
    require(data["track"] in ("S", "P", "E", "R") and re.fullmatch("L[0-8]", data["level"]), "track/level")
    require(re.fullmatch(r"v[0-9]{2,}", data["revision"]), "revision")
    require(data["status"] in ("active", "paused", "blocked", "failed", "done"), "status")
    require(type(data["pending_write"]) is bool, "pending_write")
    require(datetime.fromisoformat(data["updated_utc"]).utcoffset() == timedelta(0), "updated_utc")
    require(re.fullmatch("[a-f0-9]{40}", data["repo_commit"]), "repo_commit")
    for name in ("input_sha256", "output_sha256"):
        digest = data[name]
        require((digest is None and data["status"] != "done") or
                (isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)), name)
    if data["status"] == "done":
        require(not data["pending_write"] and data["stage"] == "done", "done / pending_write")
    for score in data["scores"].values():
        require(score is None or (number(score) and score <= 100), "scores")
    b = data["batch"]
    require(number(b["minutes_limit"]) and number(b["minutes_used"])
            and b["minutes_used"] <= b["minutes_limit"], "batch.minutes")
    require(type(b["cases_limit"]) is type(b["cases_started"]) is int
            and 0 <= b["cases_started"] <= b["cases_limit"] and b["cases_limit"] >= 1
            and (b["cases_started"] > 0 or data["round"] > 1), "batch.cases")
    require(data["skill"]["decision"] in ("add", "revise", "merge", "narrow", "simplify",
                                         "remove", "retain", "pending"), "skill.decision")


def render(data):
    run, n = data["run_id"], data["round"]
    name = f"{run}/{n:04d}"
    record = Path(f"training/progress/{name}.json")
    note = Path(f"training/skill-log/{name}.md")
    skill, b = data["skill"], data["batch"]
    report = f"""# 第 {n} 轮 · {skill['name']} · {skill['decision']}

- 适用条件　{skill['condition']}
- 验证证据　{skill['evidence']}
- 代价　{skill['tradeoff']}
- 反例　{skill['counterexample']}
- 下次验证　{skill['next_test']}

[本轮进度](../../progress/{name}.json)
"""
    if "transfer" in data:
        report += "\n## 实际设计入口\n"
        for row in data["transfer"]:
            target = row["path"]
            report += (f'\n- [{target}](../../../.agents/skills/{target}) · {row["mode"]} · '
                       f'{row["quote"]}。{row["reason"]}\n')
    handoff = f"""# 第 {n} 轮交接

[{data['case_id']} · {data['revision']} · {data['status']}]({name}.json) · [Skill 复盘](../skill-log/{name}.md)

- 阶段　{data['stage']}，未决写入　{'有，先核回执' if data['pending_write'] else '无'}
- 批次　{b['id']}，剩余 {b['minutes_limit'] - b['minutes_used']:g} 分钟，可新开 {b['cases_limit'] - b['cases_started']} 题
- 其他限制　{b['other_limits']}
- 已核　{data['checks']}
- 风险　{data['risks']}
- 恢复依赖　{data['resume_requires']}
- 下一步　{data['next_action']}
"""
    return {record: json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            note: report, Path("training/progress/NEXT.md"): handoff}


def safe_path(path):
    for p in (path, *path.parents):
        # macOS spells absolute temporary paths using these system aliases.
        if p in (Path("/tmp"), Path("/var")) and p.resolve() == Path("/private") / p.name:
            continue
        require(not p.is_symlink(), "禁止使用符号链接")


def publish(path, value, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(value.encode("utf-8"))
        if replace:
            temp.replace(path)
        else:
            os.link(temp, path)  # exclusive creation, including after an interrupted run
    finally:
        temp.unlink(missing_ok=True)


def check_batch(old, new):
    if old["id"] == new["id"]:
        for key in ("minutes_limit", "cases_limit"):
            require(new[key] <= old[key], "同一批次不能提高上限 " + key)
        for key in ("minutes_used", "cases_started"):
            require(old[key] <= new[key], "同一批次的耗用不能倒退 " + key)


def check_prior_batch(records, read, data):
    """Use the last occurrence of this batch and identify an actual continuation."""
    batch = data["batch"]
    # cases_started is cumulative. An unchanged positive value, like zero,
    # can only be a continuation. The latest run may be in another batch.
    previous_batch = None
    previous_run = None
    for n, path in reversed(records):
        prior = json.loads(read(path))
        validate(prior)
        require(prior["round"] == n and next(iter(render(prior))) == path, "历史文件与轮次不一致")
        if previous_batch is None and prior["batch"]["id"] == batch["id"]:
            previous_batch = prior["batch"]
            check_batch(previous_batch, batch)
            if batch["cases_started"] > previous_batch["cases_started"]:
                return
        if previous_run is None and prior["run_id"] == data["run_id"]:
            previous_run = prior
        if previous_batch and previous_run:
            break
    if previous_batch is None and batch["cases_started"] > 0:
        return
    require(previous_run, "新增题目须增加已开题数")
    require(previous_run["status"] in ("paused", "blocked", "active")
            and all(previous_run[k] == data[k] for k in ("case_id", "family_id", "source_id", "track", "level"))
            and (not previous_run["input_sha256"] or previous_run["input_sha256"] == data["input_sha256"]),
            "开题数未增加，只能续做身份及输入一致的未完成题目")


def record(data, check):
    validate(data)
    files = render(data)
    history, note, pointer = files
    require("transfer" in data, "每轮需交接主 Skill，见 training/SKILL-TRANSFER.md")
    for path in files:
        safe_path(path)
    # One global sequence avoids two different runs claiming the same handoff.
    previous = pointer.read_text(encoding="utf-8") if pointer.exists() else ""
    match = re.match(r"# 第 ([0-9]+) 轮交接\n", previous)
    require(not pointer.exists() or match, "NEXT.md 已手动改动，请先核对")
    last = int(match[1]) if match else 0
    n = data["round"]
    require(n == last + 1 or (n == last and previous == files[pointer]), "轮次跳号、倒退或冲突")
    if last and n > last:
        records = sorted((int(p.stem), p) for p in pointer.parent.glob("*/*.json")
                         if p.stem.isdecimal() and int(p.stem) <= last)
        require(len(records) == last and all(n == i for i, (n, _) in enumerate(records, 1)),
                "历史记录缺失或冲突")

        def read(path):
            safe_path(path)
            return path.read_bytes()

        prior = json.loads(read(records[-1][1]))
        validate(prior)
        require(matches_handoff(prior, previous), "NEXT.md 与上一轮不一致")
        check_prior_batch(records, read, data)
    for path in (history, note):
        root = path.parents[1]
        for other in root.glob("*/*" + path.suffix):
            if other.stem.isdecimal() and int(other.stem) > last:
                require(other == path, "存在未完成的记录，请先恢复")
        if path.exists():
            require(path.read_bytes() == files[path].encode("utf-8"), "历史文件不能覆盖")
    revision = check_transfer(Path.cwd(), data["repo_commit"], data["transfer"],
                              decision=data["skill"]["decision"])
    if n > 1 and any(row["mode"] in {"change", "remove"} for row in data["transfer"]):
        baseline_pointer = blob(Path.cwd(), data["repo_commit"], pointer.as_posix())
        require(baseline_pointer.startswith(f"# 第 {n-1} 轮交接\n"),
                "本轮改动的基线必须已包含上一轮交接")
    if check:
        print(files[pointer], files[note], sep="\n")
    else:
        for path in (history, note):
            if not path.exists():
                publish(path, files[path])
        if previous != files[pointer]:
            publish(pointer, files[pointer], replace=True)
    print(*files, sep="\n")
    print("主 Skill 已核", revision)
    return revision


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--example", action="store_true", help="输出脱敏 JSON 示例")
    cli.add_argument("--check", action="store_true", help="仅校验并预览，不写文件")
    cli.add_argument("input", nargs="?", type=Path, help="手工准备的脱敏 JSON 文件")
    args = cli.parse_args()
    if args.example and not (args.input or args.check):
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return
    if args.example or not args.input:
        cli.error("请选择 --example 或 [--check] JSON 文件")
    try:
        require(Path(__file__).absolute() == Path("training/record_round.py").absolute(), "请在仓库根目录运行")
        require(".." not in args.input.parts, "输入路径")
        safe_path(args.input)
        require(args.input.is_file(), "输入文件")
        record(json.loads(args.input.read_text(encoding="utf-8")), args.check)
    except (OSError, ValueError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
