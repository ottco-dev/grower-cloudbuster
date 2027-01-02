import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cloudbuster.store import default_folder


class DataFolderTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.old = self.home / ".grower-cloudbuster"
        self.new = self.home / ".config" / self.old.name

    def test_move_once(self):
        self.assertEqual(default_folder(), self.new)
        self.old.mkdir()
        for name in ("config.json", "keys.json", "history.sqlite"):
            (self.old / name).write_text(name)
        self.assertEqual(default_folder(), self.new)
        self.assertFalse(self.old.exists())
        self.assertEqual(default_folder(), self.new)
        for name in ("config.json", "keys.json", "history.sqlite"):
            self.assertEqual((self.new / name).read_text(), name)

    def test_existing_target(self):
        self.old.mkdir()
        self.new.mkdir(parents=True)
        (self.old / "config.json").write_text("old")
        (self.new / "config.json").write_text("new")
        self.assertEqual(default_folder(), self.new)
        self.assertEqual((self.old / "config.json").read_text(), "old")
        self.assertEqual((self.new / "config.json").read_text(), "new")
