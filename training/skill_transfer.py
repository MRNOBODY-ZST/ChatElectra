"""Check a reviewed claim against the production instructions in two Git revisions."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import unicodedata


# These patterns catch common mistakes. They do not replace review before staging.
PRIVATE = re.compile(
    r"(?i)(?:/Users/|/home/|\b[a-z]:[\\/]|~[\\/]|[\w.+-]+@[\w.-]+\.[a-z]+|://[^\s/]+@"
    r"|gh[pousr]_|github_pat_|sk-[\w-]{12,}|(?:AKIA|ASIA)[A-Z0-9]{16}|xox[baprs]-"
    r"|-----BEGIN [^\n]*PRIVATE KEY|bearer\s+|(?:token|secret|api[_-]?key|password|cookie|"
    r"authorization|密码|密钥)\s*[:=])"
)


def require(condition, field):
    if not condition:
        raise ValueError(f"请核对 {field}")


# A training note must not count as a production instruction. Use paths relative
# to .agents/skills, with a direct link from the owning non-training entry.
TARGET = re.compile(r"((?!learn-)[a-z][a-z0-9-]*)/(SKILL\.md|references/[a-zA-Z0-9_-]+\.md)")
EXAMPLE_TRANSFER = [{
    "path": "design-power-supply/SKILL.md",
    "mode": "pending",
    "quote": "区分外设合计、单针能力和板上自耗",
    "reason": "仅核题面，未取得各负载峰值，沿用现行核算方法待复测",
}]


def validate_rows(rows, decision=None):
    require(isinstance(rows, list) and rows, "每轮填写 transfer，见 training/SKILL-TRANSFER.md")
    seen = set()
    modes = set()
    for item in rows:
        require(isinstance(item, dict) and item.keys() == EXAMPLE_TRANSFER[0].keys(), "transfer 字段")
        for key, value in item.items():
            require(isinstance(value, str) and 0 < len(value) <= 600 and value == value.strip()
                    and value.isprintable() and "](" not in value and not PRIVATE.search(value),
                    "transfer." + key)
        require(TARGET.fullmatch(item["path"]), "transfer.path 应为正式 Skill 或其直接参考")
        require(item["path"] != "chatelectra-agent/references/oshwhub-reroute.md",
                "训练任务书不能替代日常设计方法")
        require(item["mode"] in {"change", "remove", "retain", "pending"}, "transfer.mode")
        require(len(normalize(item["quote"])) >= 8 and len(normalize(item["reason"])) >= 8,
                "transfer 需要可定位的正文和具体理由")
        require(normalize(item["reason"]) not in {
            normalize(EXAMPLE_TRANSFER[0]["reason"]),
            normalize("已分别核对单针与整板负载，现有方法能检出两者混算"),
        }, "请替换 transfer 示例理由")
        key = (item["path"], normalize(item["quote"]))
        require(key not in seen, "重复的 transfer")
        seen.add(key)
        modes.add(item["mode"])
    require(modes - {"remove"}, "撤回时还应列明继续生效的检查方法")
    if decision:
        if decision in ("retain", "pending"):
            require(not (modes & {"change", "remove"}) and decision in modes,
                    "保留或待验证必须对应已有方法")
        elif decision == "remove":
            require("remove" in modes, "撤回须注明原文")
        else:
            require("change" in modes, "声明改进必须包含主 Skill 正文变更")


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def git(root, *args):
    run = subprocess.run(["git", "--no-replace-objects", *args], cwd=root, capture_output=True)
    require(run.returncode == 0, "无法核对 Git 版本或祖先关系，请在完整仓库检查基线与 HEAD")
    return run.stdout.decode("utf-8").replace("\r\n", "\n")


def blob(root, rev, path, *, optional=False):
    entry = git(root, "ls-tree", rev, "--", path)
    if optional and not entry:
        return ""
    require(entry.startswith(("100644 blob ", "100755 blob ")) and entry.rstrip().endswith("\t" + path),
            "请先提交普通文件 " + path)
    return git(root, "show", f"{rev}:{path}")


def worktree(root, path):
    item = root
    for part in Path(path).parts:
        item = item / part
        require(not item.is_symlink(), "禁止使用符号链接")
    return item.read_text(encoding="utf-8")


def prose(text):
    # Neither catalogue descriptions, HTML comments, examples nor headings
    # constitute instructions in the body of a Skill.
    text = re.sub(r"\A---\n.*?\n---(?:\n|$)", "", text, count=1, flags=re.S)
    text = re.sub(r"<!--.*?(?:-->|$)", "", text, flags=re.S)
    text = re.sub(r"^(?:`{3,}|~{3,}).*?(?:^(?:`{3,}|~{3,})\s*$|\Z)", "", text, flags=re.M | re.S)
    return "\n".join(line for line in text.splitlines()
                     if not line.lstrip().startswith("#") and not line.startswith(("    ", "\t")))


def check_transfer(root, baseline, rows, *, revision="HEAD", decision=None, current=True):
    """Check what will ship, not just a diff in the working tree."""
    validate_rows(rows, decision)
    require(isinstance(baseline, str) and re.fullmatch("[0-9a-f]{40}", baseline), "repo_commit")
    rev = git(root, "rev-parse", "--verify", revision + "^{commit}").strip()
    git(root, "merge-base", "--is-ancestor", baseline, rev)

    @lru_cache(None)
    def read(name, before=False):
        path = ".agents/skills/" + name
        text = blob(root, baseline if before else rev, path, optional=before)
        if not before and name.endswith("/SKILL.md"):
            front = text.split("\n---\n", 1)
            require(len(front) == 2 and front[0].startswith("---\n")
                    and f"name: {name.split('/')[0]}" in front[0].splitlines()
                    and re.search(r"^description: +\S", front[0], re.M), "技能入口描述 " + path)
        if current and not before:
            require(worktree(root, path) == text, "主 Skill 工作区与提交不一致 " + path)
        return prose(text)

    for row in rows:
        target = row["path"]
        skill, page = TARGET.fullmatch(target).groups()
        entry = read(skill + "/SKILL.md")
        if page != "SKILL.md":
            entry = re.sub(r"`[^`\n]*`", "", entry)
            require(re.search(r"(?<!!)\[[^\]\n]+\]\((?:\./)?" + re.escape(page) + r"(?:#[^)]*)?\)", entry),
                    "主 Skill 没有直接链接 " + target)
        quote = row["quote"]
        before = read(target, True)
        after = read(target)
        if row["mode"] == "remove":
            require(quote in before and normalize(quote) not in normalize(after),
                    "未能确认撤回原文 " + target)
        else:
            require(quote in after, "当前主 Skill 正文缺少对应原文 " + target)
            if row["mode"] == "change":
                require(normalize(quote) not in normalize(before), "不能将旧文或标点变更算作新方法 " + target)
            else:
                require(quote in before, "复用的主 Skill 原文必须已存在于基线 " + target)
    return rev
