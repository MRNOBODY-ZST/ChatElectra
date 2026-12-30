"""Production and practice entry points share the same executable checks.

This verifies discovery paths and traceability, not model selection or PCB quality.
"""
from pathlib import Path
import unittest

from evaluation.instruction_inventory import frontmatter, link_targets


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"
# Practice, owning production Skill, page used in both contexts.
METHODS = (
    ("schematic-reading", "review-imported-netlist", "schematic-intent"),
    ("placement-style", "place-interface-group", "placement-checks"),
    ("routing-style", "pcb-routing-style", "route-checks"),
    ("routing-style", "pcb-routing-style", "via-checks"),
    ("power-layout", "design-power-supply", "return-paths"),
    ("highspeed-routing", "review-highspeed-layout", "signal-paths"),
    ("highspeed-routing", "review-highspeed-layout", "ddr-checks"),
    ("review-checklist", "review-route-copy", "copy-checks"),
)
# One regression concern per historical lesson through M2C7. Keep IDs here,
# outside the context used while designing. Future rounds have a transfer receipt.
HISTORY = {
    "k7p3": ("route-checks", "封装内孔槽"),
    "n4d2": ("route-checks", "保护缺口"),
    "q7m1": ("return-paths", "孤岛"),
    "m8f2": ("return-paths", "同侧"),
    "t6r9": ("route-checks", "借通孔转接"),
    "j9w5": ("return-paths", "电容夹在二者之间"),
    "h4v7": ("route-checks", "分叉从焊盘前移"),
    "f8n2": ("via-checks", "圆周覆盖"),
    "v6k2": ("placement-checks", "桥接器"),
    "n7y4": ("copy-checks", "重复旧段"),
    "b9q4": ("via-checks", "孔壁间距"),
    "k3v8": ("copy-checks", "两次重开"),
    "d6s3": ("via-checks", "同一尺寸比位置"),
    "r4l7": ("placement-checks", "阻焊扩展"),
    "d7l0": ("signal-paths", "差分专用"),
    "e2l1": ("ddr-checks", "最长连续离对段"),
    "q4x3": ("ddr-checks", "跨组"),
    "a4k8": ("ddr-checks", "每个负载"),
    "b5m9": ("ddr-checks", "两档"),
    "p6n4": ("ddr-checks", "变号"),
    "z7t1": ("via-checks", "截面恢复"),
    "m2c7": ("placement-checks", "原供地脚对"),
}


def links(file):
    return {ROOT / path for _, path, _ in link_targets(
        ROOT, file.relative_to(ROOT), file.read_text(encoding="utf-8"))}


class TestSkillTransferRoutes(unittest.TestCase):
    def test_shared_methods_visible_from_both_harnesses(self):
        for practice, owner, page in METHODS:
            method = SKILLS / owner / f"references/{page}.md"
            for name in (owner, "learn-" + practice):
                with self.subTest(skill=name, method=page):
                    entry = SKILLS / name / "SKILL.md"
                    wrapper = ROOT / ".claude/skills" / name / "SKILL.md"
                    self.assertIn(entry, links(wrapper))
                    self.assertEqual(*[frontmatter(p.read_text(encoding="utf-8"), name)[0]
                                       for p in (entry, wrapper)])
                    self.assertIn(method, links(entry))
                    self.assertTrue(method.is_file())

    def test_no_exercise_answers_in_method_context(self):
        tool_links = set()
        for _, owner, page in METHODS:
            method = SKILLS / owner / f"references/{page}.md"
            body = method.read_text(encoding="utf-8").lower()
            for case in HISTORY:
                self.assertNotIn(case, body, page)
            for target in links(method):
                if target.is_relative_to(ROOT / "training"):
                    self.assertEqual(target.parent, ROOT / "training/tools", method)
                    tool_links.add(target.name)
                else:
                    self.assertTrue(target.is_relative_to(SKILLS), method)
                    self.assertFalse(target.relative_to(SKILLS).parts[0].startswith("learn-"), method)
                self.assertTrue(target.is_file(), target)
        self.assertTrue({"compare_eda_assembly.py", "compare_eda_boms.py", "measure_reference_gaps.py",
                         "analyze_audit_trace_style.py", "check_route_batches.py", "pad_exit_check.py"}
                        <= tool_links)

    def test_historical_regression_index(self):
        evidence = set()
        for page in SKILLS.glob("learn-*/references/oshwhub-lessons.md"):
            evidence.update(p for p in links(page) if p.parent == ROOT / "training/oshwhub-study/lessons")
        pages = {page: SKILLS / owner / f"references/{page}.md" for _, owner, page in METHODS}
        for case, (page, check) in HISTORY.items():
            with self.subTest(case=case):
                self.assertTrue(any(p.stem.endswith("-" + case) and p.is_file() for p in evidence))
                self.assertIn(check, pages[page].read_text(encoding="utf-8"))

    def test_non_training_shortcuts(self):
        for skill, target in (
            ("chatelectra-agent", "review-imported-netlist/references/schematic-intent.md"),
            ("chatelectra-agent", "place-interface-group/SKILL.md"),
            ("chatelectra-agent", "pcb-routing-style/SKILL.md"),
            ("chatelectra-agent", "review-route-copy/SKILL.md"),
            ("review-manufacturing-outputs", "review-imported-netlist/references/schematic-intent.md"),
            ("review-bga-fanout", "pcb-routing-style/references/via-checks.md"),
            ("review-am64x-ddr-layout", "review-highspeed-layout/references/ddr-checks.md"),
            ("diagnose-ratline", "design-power-supply/references/return-paths.md"),
            ("route-selected-nets", "pcb-routing-style/references/route-checks.md"),
            ("replace-eco-traces", "pcb-routing-style/references/route-checks.md"),
        ):
            with self.subTest(skill=skill):
                self.assertIn(SKILLS / target, links(SKILLS / skill / "SKILL.md"))
