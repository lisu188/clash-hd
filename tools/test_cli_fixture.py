"""Shared CLI fixtures and checks for stream handling and test isolation."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


@contextmanager
def fixture_directory() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="hd-") as name:
        yield Path(name)


def run_script(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run a sibling Python script under the same interpreter as the test."""
    if script.parent != Path(__file__).resolve().parent or script.resolve() != script or script.suffix != ".py":
        raise ValueError(f"Expected a local Python fixture tool, got {script}")
    return subprocess.run([sys.executable, str(script), *args], text=True, capture_output=True, check=False)


class CliFixtureTests(unittest.TestCase):
    def test_reports_output_and_argument_errors_separately(self):
        script = Path(__file__).resolve()
        good = run_script(script, "--help")
        self.assertEqual(good.returncode, 0)
        self.assertIn("--help", good.stdout)
        bad = run_script(script, "--unknown-option")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("--unknown-option", bad.stderr)

    def test_other_directories_and_non_python_tools_are_rejected(self):
        with fixture_directory() as root:
            for path in (root / "helper.py", Path(__file__).resolve().with_suffix(".txt")):
                with self.assertRaises(ValueError):
                    run_script(path)

    def test_exception_cleanup_keeps_other_fixtures_intact(self):
        with fixture_directory() as first:
            keep = first / "report"
            keep.write_bytes(b"keep")
            with self.assertRaises(RuntimeError), fixture_directory() as second:
                (second / "report").write_bytes(b"discard")
                raise RuntimeError("interrupted fixture")
            self.assertFalse(second.exists())
            self.assertEqual(keep.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
