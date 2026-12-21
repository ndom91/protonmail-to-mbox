import mailbox
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from proton_export_to_mbox import write_mbox_files


class ExportTests(unittest.TestCase):
    def test_colliding_folder_names_keep_separate_messages(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folders = {}
            for i, folder in enumerate(["Work/A", "Work_A", "Work_A (2)", "work_a"]):
                path = root / f"{i}.eml"
                path.write_bytes(f"Subject: {i}\n\nBody\n".encode())
                folders[folder] = [path]

            out = root / "out"
            for _ in range(2):
                self.assertEqual(write_mbox_files(folders, out), [])
                files = list(out.glob("*.mbox"))
                self.assertEqual(len({p.name.casefold() for p in files}), 4)
                for name, subject in [
                    ("Work_A", "0"),
                    ("Work_A (3)", "1"),
                    ("Work_A (2)", "2"),
                    ("work_a (4)", "3"),
                ]:
                    with closing(mailbox.mbox(out / f"{name}.mbox", create=False)) as box:
                        self.assertEqual([msg["Subject"] for msg in box], [subject])
