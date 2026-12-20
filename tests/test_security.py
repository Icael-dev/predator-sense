import importlib.machinery
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = PROJECT_ROOT / "cli" / "predatorsense"
loader = importlib.machinery.SourceFileLoader("predatorsense_cli_sec", str(CLI_PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
cli = importlib.util.module_from_spec(spec)
loader.exec_module(cli)


class CliSecurityTests(unittest.TestCase):
    def test_safe_name_accepts_valid_identifiers(self):
        for name in ("default", "gaming-1", "theme_v2.0", "A1"):
            self.assertEqual(cli._safe_name(name), name)

    def test_safe_name_rejects_traversal_and_separators(self):
        for bad in ("", ".", "..", ".hidden", "../evil", "a/b", "a\\b", "a..b", "foo bar"):
            with self.assertRaises(SystemExit):
                cli._safe_name(bad)

    def test_resolve_child_file_blocks_symlink_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "profiles"
            base.mkdir()
            outside = root / "secret.json"
            outside.write_text('{"secret": true}')
            (base / "link.json").symlink_to(outside)
            (base / "ok.json").write_text("{}")

            self.assertIsNone(cli._resolve_child_file(base, "link.json"))
            self.assertIsNone(cli._resolve_child_file(base, "../secret.json"))
            self.assertEqual(
                cli._resolve_child_file(base, "ok.json"),
                (base / "ok.json").resolve(),
            )

    def test_atomic_write_text_refuses_symlink_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target.txt"
            target.write_text("original")
            link = root / "link.txt"
            link.symlink_to(target)

            with self.assertRaises(SystemExit):
                cli._atomic_write_text(link, "overwritten")
            self.assertEqual(target.read_text(), "original")

    def test_atomic_write_text_writes_content_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "nested" / "config.json"
            cli._atomic_write_text(out, '{"ok": true}')
            self.assertEqual(out.read_text(), '{"ok": true}')

    def test_read_plugin_description_uses_ast_without_exec(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "pwned"
            plugin = Path(tmp) / "anim.py"
            plugin.write_text(
                f'DESCRIPTION = "safe desc"\n'
                f'open({str(marker)!r}, "w").write("executed")\n'
            )

            self.assertEqual(cli._read_plugin_description(plugin), "safe desc")
            self.assertFalse(marker.exists())

    def test_check_plugin_safe_for_root_rejects_non_root_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "user_anim.py"
            plugin.write_text("DESCRIPTION = 'x'\n")
            fake_stat = mock.Mock(st_uid=1000, st_mode=0o100644)
            with mock.patch("os.geteuid", return_value=0), \
                 mock.patch.object(Path, "stat", return_value=fake_stat):
                with self.assertRaises(SystemExit):
                    cli._check_plugin_safe_for_root(plugin)


if __name__ == "__main__":
    unittest.main()
