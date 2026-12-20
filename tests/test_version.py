import subprocess
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class VersionConsistencyTests(unittest.TestCase):
    def test_version_is_single_source_of_truth(self):
        version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

        # No other source file should hardcode the version literal.
        for rel in (
            "cli/predatorsense",
            "app/data.py",
            "kernel/Makefile",
            "kernel/dkms.conf",
            "kernel/predatorsense-main.c",
        ):
            text = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn(version, text, f"hardcoded version {version} found in {rel}")

    def test_dkms_conf_reads_version_file(self):
        expected = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        result = subprocess.run(
            ["bash", "-c", 'source kernel/dkms.conf && printf "%s" "$PACKAGE_VERSION"'],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.stdout, expected)

    def test_cli_version_flag_outputs_version(self):
        version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "cli" / "predatorsense"), "--version"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.stdout.strip(), f"predatorsense {version}")


if __name__ == "__main__":
    unittest.main()
