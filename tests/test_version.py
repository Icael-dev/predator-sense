import re
import subprocess
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class VersionConsistencyTests(unittest.TestCase):
    def test_version_file_matches_dkms_and_kernel_fallback(self):
        version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

        dkms_conf = (PROJECT_ROOT / "kernel" / "dkms.conf").read_text(encoding="utf-8")
        match = re.search(r'^PACKAGE_VERSION="([^"]+)"', dkms_conf, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), version)

        main_c = (PROJECT_ROOT / "kernel" / "predatorsense-main.c").read_text(encoding="utf-8")
        c_match = re.search(r'#define PREDATORSENSE_VERSION "([^"]+)"', main_c)
        self.assertIsNotNone(c_match)
        self.assertEqual(c_match.group(1), version)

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
