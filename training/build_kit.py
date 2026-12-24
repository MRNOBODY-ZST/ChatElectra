"""Build the offline ChatElectra PCB practice kit from the current Git commit."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


BENCHMARK = "evaluation/AgenticPCBDesignBenchmark/"
PREFIX = "ChatElectra-Training/"
SELECT = [
    ".gitignore", "AGENTS.md", "CLAUDE.md", ".agents/skills", ".claude/skills",
    "docs/PCB-Training-Plan.md", "docs/PCB-Training-Sources.md", "docs/PCB-Training-OSHWHub.md",
    "docs/PCB-Training-Coverage.md", "tests/test_training_coverage.py",
    "training/README.md", "training/PROMPT.md", "training/record_round.py", "training/sync_round.py",
    "tests/test_training_progress.py", "tests/test_training_sync.py", "tests/test_training_sources.py",
    "tests/test_pcb_geometry.py", "tests/test_terminal_review.py", "tests/test_fabrication_screen.py",
    "tests/test_training_drc_scale.py", "tests/test_silk_clearance.py", "tests/test_pullup_release.py",
    "tests/test_placement_delta.py", "tests/test_tps25730ad_contract.py", "tests/test_discharge_screen.py",
    "tests/test_l3_run02.py", "tests/test_l3_run03.py", "tests/test_l3_run04.py", "tests/test_l3_run05.py",
    "evaluation/drill_excellon.py", "evaluation/drill_match.py", "evaluation/pour_contours.py",
    "tests/test_drill_trace.py", "tests/test_barrel_paths.py",
    "tests/test_assembly_variant.py", "companion/manufacturing.py",
] + [BENCHMARK + path for path in (
    "L3/L3-STM32F411.epro", "Boards.csv", "Scorecard.csv", "README.md", "Prompts.md",
    "Scoring.md", "score.py", "Results/L3-STM32F411-Run04", "Results/L3-STM32F411-Run05",
)]
SECRET = re.compile(
    rb"(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{40,}"
    rb"|sk-[A-Za-z0-9_-]{35,}|AKIA[A-Z0-9]{16}|https?://[^\s/]+:[^\s/]+@|/(?:Users|home)/(?!demo/)[a-z0-9_.-]+/)"
)


def require(value, message):
    if not value:
        raise SystemExit(message)


def git(*args):
    return subprocess.check_output(["git", *args])


def export(rev):
    # Compare against the tree, so export-ignore or text conversion cannot silently omit/modify content.
    tree = git("ls-tree", "-r", "-z", rev, "--", *SELECT)
    expected = {}
    for record in tree.split(b"\0"):
        if not record:
            continue
        header, raw = record.split(b"\t", 1)
        name = raw.decode("utf-8")
        mode, kind, oid = header.decode().split()
        require(kind == "blob" and mode in ("100644", "100755"), f"not a regular file: {name}")
        require(not re.search(r"(?:^|/)(?:\.env|\.git/|runs/|progress/|skill-log/|PCB-Training-Kit|secrets?/|credentials|id_rsa)|\.(?:pem|p12|pfx|key)$", name, re.I),
                f"excluded file: {name}")
        require(not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
                and "\\" not in name and name.isprintable(), f"unsafe path: {name}")
        expected[name] = oid
    for item in SELECT:
        require(item in expected or any(p.startswith(item + "/") for p in expected),
                f"missing from HEAD: {item}")
    files = {}
    # Keep committed line endings even on Windows. Still verify every blob below.
    archive = git("-c", "core.autocrlf=false", "archive", "--format=zip", rev, "--", *SELECT)
    with ZipFile(BytesIO(archive)) as z:
        for member in z.infolist():
            if member.is_dir():
                continue
            name = member.filename
            require(name in expected and name not in files, f"unexpected or duplicate: {name}")
            data = z.read(member)
            # Let Git handle SHA-1 / SHA-256 as appropriate for this repository.
            oid = subprocess.check_output(["git", "hash-object", "--stdin"], input=data).decode().strip()
            require(expected[name] == oid, f"archive differs from HEAD: {name}")
            if not name.lower().endswith((".png", ".epro", ".zip")):
                require(not SECRET.search(data), f"private material suspected: {name}")
            files[name] = data
    require(set(files) == set(expected), f"missing archive entries: {sorted(set(expected)-set(files))}")
    for rev_name in ["Run04", "Run05"]:
        name = "L3-STM32F411-" + rev_name
        for item in (name + ".epro", "Gerber.zip", "README.md"):
            require(BENCHMARK + "Results/" + name + "/" + item in files, f"missing {name}/{item}")
    return files


def extract_scripts(plan, rev):
    section = plan.split("\n## 练习脚本\n", 1)
    require(len(section) == 2, "missing practice section")
    section = section[1].split("\n## ", 1)[0]
    examples = re.findall(r"^```sh\n(.*?)^```[ \t]*$", section, re.M | re.S)
    require(len(examples) >= 2, "missing calibration scripts")
    practice = "\n".join(x.rstrip() for x in examples[:2]) + "\n"
    require("test_fabrication_screen.py" in practice and "test_l3_run05.py" in practice,
            "calibration scripts changed. Check the first two shell blocks.")
    init = plan.split("\n### 首次初始化\n", 1)
    require(len(init) == 2, "missing initialization section")
    first = re.search(r"^```sh\n(.*?)^```[ \t]*$", init[1], re.M | re.S)
    py = first and re.search(r"^python3 - <<'PY'\n(.*?)^PY[ \t]*$", first[1], re.M | re.S)
    require(py, "no Python heredoc in the first initialization example")
    code = py[1]
    needle = 'subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()'
    root = 'root = Path("training/runs")'
    require(code.count(needle) == code.count(root) == 1, "initialization changed, review offline adaptation")
    code = code.replace(needle, repr(rev) + ', "repo_source": "offline-excerpt"')
    code = code.replace(root, 'root = Path(__file__).resolve().parent / "training/runs"')
    require("subprocess." not in code and 'case = "T0001"' in code, "unexpected initialization flow")
    code = re.sub(r'("minutes_limit":\s*)\d+', r"\g<1>45", code)
    require(re.search(r'"minutes_limit":\s*45\b', code), "no offline time limit")
    code += r'''
batch = root / "batch.md"
if not batch.exists():
    batch.write_text("# 离线演示 " + state["run_id"] + "\n\n本批仅 T0001 一题，预留 45 分钟，累计 0 分钟。首稿后最多修订两次。不得使用付费服务或推送。达到预算后写入交接记录。\n", encoding="utf-8")
print(dest, state["next_action"])
'''
    compile(code, "init-practice.py", "exec")
    return code.encode(), practice.encode()


def intro(rev):
    return f"""# ChatElectra 原理图与 PCB 训练交接包

本包摘自 Git 提交 `{rev}`，用于普通练习和工具校准。含 Run04、Run05 参考答案，不能把本包交给正式盲测的答题者。

## 在线训练

在获授权的完整 ChatElectra Git 仓库中核对最新 main，按用户指令执行 [training/PROMPT.md](training/PROMPT.md)。另见[训练计划](docs/PCB-Training-Plan.md)、[按基准板看 OSHWHub 项目](docs/PCB-Training-OSHWHub.md)和[选题库](docs/PCB-Training-Sources.md)。本包的文件是快照，最新 main 优先。新批次默认最多 3 题或 120 分钟，先到即停。旧批次沿用剩余额度，换账号、换机器和恢复会话均不重置。先核对进度、未决操作及授权，再继续下一步。

[覆盖清单](docs/PCB-Training-Coverage.md)仅反映构建时的公开快照。本包不含 Git 历史、账号凭据、私人运行资料或逐轮交接记录。按计划在完整仓库与另行授权的交接资料中恢复进度。只有已获授权的完整仓库可执行相应 Git 同步，禁止从离线目录推送。不要覆盖已有工作区。

## 离线校准

解压到空目录，在含本文件的目录内操作。用可信来源的外部校验文件核对 ZIP 后，再用下列命令验证各文件。建议使用 Python 3.13、Git 和 POSIX shell。同步测试只用临时本地 Git 仓库。依赖可在联网时预装，也可从本地软件包缓存安装。校准脚本本身不操作 EDA，不联网。

```sh
shasum -a 256 -c SHA256SUMS
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-practice.txt
bash check-practice.sh
python3 -m unittest discover -s tests -p 'test_training*.py'
python3 tests/test_silk_clearance.py -v
python3 tests/test_drill_trace.py -v
python3 tests/test_barrel_paths.py -v
python3 -m unittest discover -s tests -p 'test_assembly_variant.py' -v
python3 -m unittest discover -s tests -p 'test_terminal_review.py' -v
python3 tests/test_pullup_release.py -v
python3 tests/test_discharge_screen.py -v
python3 tests/test_placement_delta.py -v
python3 tests/test_tps25730ad_contract.py -v
```

预期 Run04 的钻孔触盘数为 8，Run05 为 0，相关制造检查和工程回归测试通过。丝印回归会核两版已知冲突，跳过测试不计通过。若不一致，先核对版本和文件摘要。可选 `python3 init-practice.py` 仅初始化离线演示题 T0001，一题共 45 分钟，重复执行会拒绝重名。不要用该脚本恢复真实批次。

本包含 Codex 和 Claude Code 的 Skill、L3 原题与两套校准工程、复算和同步工具及测试。其他级别的原工程和部分文档链接需要完整仓库。EDA 客户端、插件和第三方练习工程需按授权另行取得。
""".encode()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path)
    dest = parser.parse_args().output_directory.resolve()
    root = Path.cwd().resolve()
    require(git("rev-parse", "--show-prefix").strip() == b"", "run from the repository root")
    require(not dest.is_relative_to(root), "select an output directory outside the repository")
    rev = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    stamp = int(git("show", "-s", "--format=%ct", rev))
    timestamp = datetime.fromtimestamp(stamp, timezone.utc).timetuple()[:6]
    files = export(rev)
    plan = files["docs/PCB-Training-Plan.md"].decode()
    files["init-practice.py"], files["check-practice.sh"] = extract_scripts(plan, rev)
    files["START-HERE.md"] = intro(rev)
    files["requirements-practice.txt"] = b"shapely==2.1.2\ngerbonara==1.6.3\nnumpy==2.5.5\nscipy==1.18.1\n"
    files["SHA256SUMS"] = "".join(
        sha256(files[name]).hexdigest() + "  " + name + "\n" for name in sorted(files)
    ).encode()
    dest.mkdir(parents=True, exist_ok=True)
    filename = "PCB-Training-Kit.zip"
    target = dest / filename
    checksum = dest / (filename + ".sha256")
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        bundle = Path(tmp) / filename
        with ZipFile(bundle, "w") as z:
            for name, data in sorted(files.items()):
                item = ZipInfo(PREFIX + name, timestamp)
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | 0o644) << 16
                z.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(bundle) as z:
            require(z.testzip() is None and len(z.infolist()) == len(files), "invalid output ZIP")
        digest = sha256(bundle.read_bytes()).hexdigest()
        check = Path(tmp) / checksum.name
        check.write_bytes(f"{digest}  {filename}\n".encode())
        require(git("rev-parse", "HEAD").decode().strip() == rev, "HEAD changed during build")
        for src, dst in ((bundle, target), (check, checksum)):
            require(not dst.is_symlink() and (not dst.exists() or src.read_bytes() == dst.read_bytes()),
                    f"refusing to overwrite a different file: {dst}")
        for src, dst in ((bundle, target), (check, checksum)):
            if not dst.exists():
                src.replace(dst)
    print(f"Source {rev}\n{len(files)} entries, {target.stat().st_size} bytes\n{target}\n{checksum}\n{digest}")


if __name__ == "__main__":
    main()
