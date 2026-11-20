"""Run with: python3 -m unittest discover -s tests"""

from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "dot_local/bin/executable_ime-config"


class ImeConfigTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "config1.db"
        # Minimal protobuf: Config { general_config { config_version: 1 } }.
        self.db.write_bytes(b"\x0a\x02\x08\x01")
        self.config = self.root / "config.toml"
        self.roman = self.root / "romaji.tsv"

    def cli(self, action):
        result = subprocess.run(
            ["uv", "run", "--script", str(SCRIPT), action, "--db", str(self.db), "--config", str(self.config)],
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_diff_previews_replacements_without_writing(self):
        tables = 'custom_keymap_table = "keymap.tsv"\ncustom_roman_table = "romaji.tsv"\n[character_forms]\n'
        keymap = self.root / "keymap.tsv"
        header = "status\tkey\tcommand\n"
        keymap.write_text(header + "Composition\tF1\tCommit\n", encoding="utf-8")
        self.roman.write_text("ka\tか\nka\tか\n", encoding="utf-8")
        self.config.write_text(tables + '"A" = ["half_width", "full_width"]\n', encoding="utf-8")
        self.cli("apply")
        original = self.db.read_bytes()
        backups = set(self.root.glob("config1.db.backup-*"))

        keymap.write_text(header + "Composition\tF1\tCancel\n", encoding="utf-8")
        self.roman.write_text("ka\tか\nki\tき\n", encoding="utf-8")
        self.config.write_text(tables + '"A" = ["half_width", "last_form"]\n', encoding="utf-8")
        preview = self.cli("diff")
        for line in ("-Composition\tF1\tCommit", "+Composition\tF1\tCancel", "-ka\tか", "+ki\tき",
                     "-'A': input=half_width conversion=full_width", "+'A': input=half_width conversion=last_form"):
            self.assertIn(line, preview.splitlines())
        self.assertEqual(self.db.read_bytes(), original)
        self.assertEqual(set(self.root.glob("config1.db.backup-*")), backups)

        self.assertEqual(self.cli("apply").partition("Backup: ")[0], preview)
        new_backups = set(self.root.glob("config1.db.backup-*")) - backups
        self.assertEqual(len(new_backups), 1)
        self.assertEqual(new_backups.pop().read_bytes(), original)
        self.assertEqual(self.cli("diff").strip(), "No changes.")

    def test_empty_custom_table_and_byte_only_change(self):
        self.config.write_text('custom_roman_table = "romaji.tsv"\n', encoding="utf-8")
        self.roman.write_bytes("\ufeffka\tか\r\n".encode())
        preview = self.cli("diff")
        self.assertIn("no custom table stored", preview)
        self.assertIn("+ka\tか", preview.splitlines())
        self.cli("apply")

        self.roman.write_bytes("ka\tか".encode())
        self.assertIn("rows match", self.cli("diff"))
        self.cli("apply")
        self.assertEqual(self.cli("diff").strip(), "No changes.")
