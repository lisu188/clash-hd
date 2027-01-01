"""Check the path filters for the expensive battle jobs without running a game."""
from __future__ import annotations

import ast
import re
import subprocess
import unittest
from collections import defaultdict
from fnmatch import fnmatchcase
from pathlib import Path

from run_battle_contracts import SUITES


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
FILTER = re.compile(
    r"^  pull_request:\n    paths: &inputs\n((?:      - '[^'\n]+'\n)+)"
    r"  push:\n    branches: \[main\]\n    paths: \*inputs\n  workflow_dispatch:$",
    re.MULTILINE,
)
# These are read as data or affect the checked-out bytes, outside Python imports.
DATA = {".gitattributes", "probes/cdb/map/clash95_post_owner_tile_visibility_extra.cdb"}


def python_inputs(entries):
    """Over-approximate imports and script references, including lazy ones."""
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.py"], cwd=ROOT, text=True, encoding="utf-8"
    )
    by_stem = defaultdict(set)
    for name in files.strip("\0").split("\0"):
        by_stem[Path(name).stem].add(name)
    pending = set(entries)
    seen = set()
    while pending:
        path = pending.pop()
        seen.add(path)
        source = (ROOT / path).read_text(encoding="utf-8-sig")
        names = set()
        for node in ast.walk(ast.parse(source, filename=path)):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names.update(item.name.rsplit(".", 1)[-1] for item in node.names)
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.add(node.module.rsplit(".", 1)[-1])
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                names.update(re.findall(r"\b([A-Za-z_]\w*)\.py\b", node.value))
        for name in names - {"__init__"}:
            pending.update(by_stem[name] - seen)
    return seen


def matches(path, patterns):
    # Only the single-component '*' and directory '/**' forms are used here.
    for pattern in patterns:
        if pattern.endswith("/**"):
            if path.startswith(pattern[:-2]):
                return True
        elif pattern.count("/") == path.count("/") and fnmatchcase(path, pattern):
            return True
    return False


class WorkflowInputs(unittest.TestCase):
    def test_wildcards_keep_directory_boundaries(self):
        self.assertTrue(matches("src/patcher/sub/module.py", ["src/patcher/**"]))
        self.assertTrue(matches("tools/build_test.py", ["tools/build_*.py"]))
        self.assertFalse(matches("tools/build_a/script.py", ["tools/build_*.py"]))
        self.assertFalse(matches("src/patcher2/file.py", ["src/patcher/**"]))

    def test_automatic_runs_cover_the_source_inputs(self):
        entries = set()
        filters = {}
        for file in sorted(WORKFLOWS.glob("*-contracts.yml")):
            if not file.name.startswith(("battle-", "native-unit-count-")):
                continue
            text = file.read_text(encoding="utf-8")
            match = FILTER.search(text)
            self.assertIsNotNone(match, file.name)
            patterns = re.findall(r"'([^']+)'", match[1])
            self.assertFalse(any(item.startswith("!") for item in patterns))
            if file.name == "battle-field-source-contracts.yml":
                self.assertIn('python -B tools/run_battle_contracts.py "$SUITE" --workers 4', text)
                keys = re.findall(r"^          - key: ([a-z0-9-]+)$", text, re.MULTILINE)
                groups = re.findall(r"^            ([a-z0-9|-]+)\)\n"
                                    r'              python -B tools/run_battle_contracts\.py ', text, re.MULTILINE)
                self.assertEqual(len(groups), 1)
                self.assertCountEqual(groups[0].split("|"), SUITES)
                self.assertCountEqual([key for key in keys if key in SUITES], SUITES)
                entries.add("tools/run_battle_contracts.py")
                entries.update(f"tools/test_battle_profile_{suffix}.py" for suffix, _, _ in SUITES.values())
            scripts = re.findall(r"\btest_battle_profile[a-z0-9_]*\b", text)
            self.assertTrue(scripts, file.name)
            entries.update(f"tools/{script}.py" for script in scripts)
            filters[file.relative_to(ROOT).as_posix()] = patterns
        self.assertTrue(filters)
        # Keep a common superset for the interdependent native and modeled suites.
        inputs = python_inputs(entries) | DATA
        for path, patterns in filters.items():
            with self.subTest(workflow=path):
                missing = sorted(f for f in inputs | {path} if not matches(f, patterns))
                self.assertEqual(missing, [], "Changes would skip dependent tests")
                for other in ("README.md", "tools/test_launcher_ui.py",
                              "tools/pack_player_windows.py", "tools/update_readme_screenshots.py"):
                    self.assertFalse(matches(other, patterns), other)
        print(f"Checked {len(filters)} workflows, {len(entries)} test modules and {len(inputs)} inputs")


if __name__ == "__main__":
    unittest.main()
