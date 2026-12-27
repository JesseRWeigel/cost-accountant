"""Protect source evidence from an accidentally identical ledger destination."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


class TestOutputSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.stages = self.root / "stages.jsonl"
        self.stages.write_text(json.dumps({
            "stage_id": "one", "session": "fixture", "model": "claude-opus-5",
            "tokens": {"input": 1000}, "artifacts": ["out/example.txt"]
        }) + "\n")

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "accountant.cli", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def assert_preserved(self, source, args):
        before = source.read_bytes()
        result = self.run_cli(*args)
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("input", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_recording_cannot_be_its_own_output(self):
        self.assert_preserved(self.stages, [
            "extract", "--stages-from", str(self.stages), "--out", str(self.stages)])

    def test_hardlink_and_symlink_aliases_cannot_overwrite_recording(self):
        for kind in ("hardlink", "symlink"):
            with self.subTest(kind=kind):
                source = self.root / (kind + ".jsonl")
                shutil.copyfile(self.stages, source)
                alias = self.root / (kind + ".json")
                if kind == "hardlink":
                    os.link(source, alias)
                else:
                    alias.symlink_to(source)
                self.assert_preserved(source, [
                    "extract", "--stages-from", str(source), "--out", str(alias)])

    def test_pricing_profile_cannot_be_output(self):
        profile = self.root / "rates.json"
        shutil.copyfile(ROOT / "pricing.json", profile)
        self.assert_preserved(profile, ["--pricing", str(profile), "extract",
            "--stages-from", str(self.stages), "--out", str(profile)])

    def test_transcript_not_selected_by_limit_still_must_not_be_overwritten(self):
        transcripts = self.root / "transcripts"
        transcripts.mkdir()
        first = transcripts / "a.jsonl"
        second = transcripts / "b.jsonl"
        for source in (first, second):
            source.write_text(json.dumps({"uuid": "request", "requestId": "req",
                "message": {"model": "claude-opus-5", "usage": {"input_tokens": 1000}}}) + "\n")
        self.assert_preserved(second, ["extract", "--transcripts", str(transcripts),
            "--limit", "1", "--out", str(second)])

    def test_distinct_output_is_written_and_can_be_replaced(self):
        destination = self.root / "ledger.json"
        destination.write_text("previous output")
        before = self.stages.read_bytes()
        result = self.run_cli("extract", "--stages-from", str(self.stages),
                              "--out", str(destination))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(destination.read_text())["reconciled"])
        self.assertEqual(self.stages.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
