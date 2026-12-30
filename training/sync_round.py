"""Preview a reviewed checkpoint, or commit and publish just this round to ChatElectra main."""

import argparse
import json
from pathlib import Path
import subprocess

if __package__:
    from .record_round import check_prior_batch, matches_handoff, record, render, require, safe_path, validate
else:
    from record_round import check_prior_batch, matches_handoff, record, render, require, safe_path, validate


PROJECT = "MRNOBODY-ZST/ChatElectra"
URLS = {prefix + PROJECT + suffix
        for prefix in ("https://github.com/", "git@github.com:", "ssh://git@github.com/")
        for suffix in ("", ".git")}
REMOTE = "refs/remotes/origin/main"


def git(*args):
    return subprocess.check_output(["git", *args], encoding="utf-8").strip()


def verify_origin():
    for direction in ([], ["--push"]):
        urls = git("remote", "get-url", *direction, "--all", "origin").splitlines()
        require(len(urls) == 1 and urls[0] in URLS, "origin 的读写地址须同为 " + PROJECT)


def fetch():
    git("fetch", "--no-tags", "origin", "refs/heads/main:" + REMOTE)


def touched(commit):
    return set(git("diff-tree", "--no-commit-id", "--no-renames", "-r", "--name-only",
                   "-z", commit).rstrip("\0").split("\0"))


def check_history(head, files, included):
    """Remote must be an ancestor. Never sweep unreviewed local commits into a push."""
    git("merge-base", "--is-ancestor", REMOTE, head)
    ahead = git("rev-list", "--reverse", f"{REMOTE}..{head}").splitlines()
    paths = {path.as_posix() for path in files}
    for commit in ahead:
        require(len(git("rev-list", "--parents", "-n1", commit).split()) == 2, "不自动推送合并提交")
    # A previous push may have failed after the local checkpoint commit.
    if ahead and touched(head) == paths:
        ahead.pop()
    require(set(ahead) == set(included), "待推送历史与 --include 全长提交清单不一致")
    for commit in ahead:
        for path in touched(commit):
            require(path.startswith((".agents/skills/", ".claude/skills/", "tests/",
                                     "docs/PCB-Training-", "training/"))
                    and not path.startswith(("training/runs/", "training/progress/", "training/skill-log/"))
                    and path.endswith((".py", ".md", ".mjs", ".yaml")), "额外提交路径 " + path)
    if ahead:
        git("diff", "--check", REMOTE, head)


def check_remote_sequence(data):
    """The published checkpoint, not a possibly edited local NEXT, determines the next number."""
    paths = git("ls-tree", "-r", "--name-only", REMOTE, "--",
                "training/progress", "training/skill-log").splitlines()
    records = sorted((int(p.stem), p) for p in map(Path, paths)
                     if p.suffix == ".json" and p.stem.isdecimal())
    if not records:
        require(data["round"] == 1 and not paths, "空远端只接受首轮")
        return
    last, latest = records[-1]
    require([n for n, _ in records] == list(range(1, len(records) + 1)), "远端历史缺号或重号")
    require(data["round"] in (last, last + 1), "远端轮次不连续，请先同步上一轮")
    def read(path):
        return subprocess.check_output(["git", "show", f"{REMOTE}:{path.as_posix()}"])

    previous = json.loads(read(latest))
    validate(previous)
    require(previous["round"] == last, "远端文件轮次")
    for path, value in render(previous).items():
        raw = read(path)
        require(matches_handoff(previous, raw.decode("utf-8")) if path.name == "NEXT.md"
                else raw == value.encode(), f"远端进度和复盘不一致 {path}")
    if data["round"] == last:
        require(render(previous) == render(data), "不能覆盖远端已发布轮次")
    else:
        check_prior_batch(records, read, data)
        for path in list(render(data))[:2]:
            require(path.as_posix() not in paths, "远端已有本轮文件")


def sync(data, included, publish):
    require(git("rev-parse", "--show-prefix") == "", "请在仓库根目录运行")
    require(git("branch", "--show-current") == "main", "请在 main 上交接")
    verify_origin()
    require(data["repo_commit"] != "0" * 40 and data["run_id"] != "demo-01", "禁止提交模板")
    checked_revision = record(data, check=True)
    files = render(data)
    # Git object names and diff-tree output use '/' even on Windows.
    paths = [path.as_posix() for path in files]
    for path, value in files.items():
        require(path.read_bytes() == value.encode(), f"{path} 与摘要不一致，请先运行 record_round.py")
    head = git("rev-parse", "HEAD")
    require(checked_revision == head, "核验主 Skill 后 HEAD 已变更")
    if publish:
        fetch()
    check_history(head, files, included)
    check_remote_sequence(data)
    if not publish:
        print("仅预览，未提交、未推送。已核本地 origin/main 快照。")
        return
    # Empty or unrelated changes never enter the checkpoint. Check the committed
    # object as well as the working tree before sending the pinned object ID.
    for path in git("diff", "--cached", "--name-only", "--", *paths).splitlines():
        require(subprocess.check_output(["git", "show", ":" + path]) == files[Path(path)].encode(),
                "已暂存另一版进度，请先检查暂存区")
    if git("status", "--porcelain", "--", *paths):
        require(git("rev-parse", "HEAD") == head, "本地 HEAD 已变更")
        git("add", "--", *paths)
        git("diff", "--cached", "--check", "--", *paths)
        git("commit", "--only", "-m", f"记录第 {data['round']} 轮 PCB 训练进度与 Skill 复盘",
            "--", *paths)
        head = git("rev-parse", "HEAD")
        require(git("rev-parse", head + "^") == checked_revision,
                "进度提交与已核主 Skill 不在同一版本")
    check_history(head, files, included)
    for path, value in files.items():
        content = subprocess.check_output(["git", "show", f"{head}:{path.as_posix()}"])
        require(content == value.encode() and git("ls-tree", head, path.as_posix()).startswith("100644 "),
                "提交中的进度文件内容或类型不符")
    if git("rev-parse", REMOTE) != head:
        require(touched(head) == set(paths), "末次提交必须只含本轮三个文件")
        verify_origin()
        git("push", "--no-follow-tags", "--recurse-submodules=no", "origin", head + ":refs/heads/main")
    fetch()
    git("merge-base", "--is-ancestor", head, REMOTE)
    print(f"已核验 https://github.com/{PROJECT}/commit/{head}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="已复核的本轮脱敏 JSON")
    parser.add_argument("--include", action="append", default=[], help="额外已审提交的完整 SHA，可重复")
    parser.add_argument("--publish", action="store_true", help="仅获授权时提交并推送，默认本地预览")
    args = parser.parse_args()
    try:
        safe_path(args.input)
        sync(json.loads(args.input.read_text(encoding="utf-8")), args.include, args.publish)
    except (ValueError, OSError, OverflowError, subprocess.CalledProcessError) as error:
        parser.error(f"未确认同步。检查 Git 状态、远端及本轮记录后再试。{error}")


if __name__ == "__main__":
    main()
