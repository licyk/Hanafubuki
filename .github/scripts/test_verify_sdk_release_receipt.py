"""Regression tests for the SDK-only recovery publication gate."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("verify-sdk-release-receipt.py")
VERSION = "1.2.3"
COMMIT = "a" * 40


def publication(**changes):
    receipt = {
        "version": VERSION,
        "commit": COMMIT,
        "artifactCount": 11,
        "remoteFileCount": 16,
        "providers": ["huggingface", "modelscope"],
    }
    receipt.update(changes)
    lines = ["Starting a release publication", *json.dumps(receipt, indent=2).splitlines(), "Post job cleanup."]
    return "\n".join("2027-01-02T00:00:00.1234567Z " + line for line in lines)


class RecoveryReceiptTests(unittest.TestCase):
    def run_verifier(self, log, version=VERSION, commit=COMMIT):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "job.log"
            path.write_text(log, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(SCRIPT), str(path), version, commit],
                capture_output=True,
                text=True,
            )

    def test_exact_published_identity(self):
        result = self.run_verifier(publication())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(COMMIT, result.stdout)

    def test_version_or_commit_mismatch(self):
        for receipt in (publication(version="1.2.4"), publication(commit="b" * 40)):
            with self.subTest(receipt=receipt):
                self.assertNotEqual(self.run_verifier(receipt).returncode, 0)

    def test_missing_or_ambiguous_receipt(self):
        for log in ("no successful receipt", publication() + "\n" + publication()):
            with self.subTest(log=log):
                self.assertNotEqual(self.run_verifier(log).returncode, 0)

    def test_incomplete_desktop_publication(self):
        for log in (publication(providers=["huggingface"]), publication(artifactCount=0), publication(remoteFileCount=True)):
            with self.subTest(log=log):
                self.assertNotEqual(self.run_verifier(log).returncode, 0)

    def test_invalid_requested_identity(self):
        self.assertNotEqual(self.run_verifier(publication(), version="latest").returncode, 0)
        self.assertNotEqual(self.run_verifier(publication(), commit="a" * 7).returncode, 0)


if __name__ == "__main__":
    unittest.main()
