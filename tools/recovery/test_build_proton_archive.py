# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from build_proton_archive import build_archive_tree


class BuildProtonArchiveTest(unittest.TestCase):
    def test_existing_stage_directory_is_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            stage = Path(d) / "existing-stage"
            stage.mkdir()
            sentinel = stage / "keep.txt"
            sentinel.write_text("do not delete")

            with self.assertRaises(FileExistsError):
                build_archive_tree(
                    repo_root=Path(d) / "missing-repo",
                    full_dump_dir=Path(d) / "missing-full",
                    small_backup_dir=Path(d) / "missing-small",
                    boot0_path=None,
                    boot1_path=None,
                    loader_path=Path(d) / "missing-loader.bin",
                    ota_upx_path=None,
                    stage_dir=stage,
                )

            self.assertEqual(sentinel.read_text(), "do not delete")

    def test_build_archive_tree_and_tar(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            repo = root / "repo"
            (repo / "tools" / "recovery").mkdir(parents=True)
            (repo / "tools" / "recovery" / "sahara_id.py").write_text("# tool\n")
            (repo / "EDL_RECOVERY_REPORT.md").write_text("# report\n")
            (repo / "docs" / "edl-recovery").mkdir(parents=True)
            (repo / "docs" / "edl-recovery" / "README.md").write_text("# docs\n")

            full_dir = root / "full"
            full_dir.mkdir()
            for f in ("mmcblk0_user_area.raw", "gpt_main0.bin", "gpt_backup0.bin", "manifest.json"):
                (full_dir / f).write_bytes(b"FULL-" + f.encode())

            small_dir = root / "small"
            small_dir.mkdir()
            for f in ("boot.img", "recovery.img", "vbmeta.img", "manifest.json"):
                (small_dir / f).write_bytes(b"SMALL-" + f.encode())

            loader = root / "loader.bin"
            loader.write_bytes(b"LOADER")
            ota = root / "update.upx"
            ota.write_bytes(b"OTA")

            stage = root / "stage" / "konos-archive"
            tar_out = root / "out" / "konos-archive.tar"
            res = build_archive_tree(
                repo_root=repo,
                full_dump_dir=full_dir,
                small_backup_dir=small_dir,
                boot0_path=None,
                boot1_path=None,
                loader_path=loader,
                ota_upx_path=ota,
                stage_dir=stage,
                tar_out=tar_out,
            )
            self.assertTrue((stage / "SHA256SUMS").is_file())
            manifest = json.loads((stage / "ARCHIVE_MANIFEST.json").read_text())
            self.assertTrue(manifest["ota_included"])
            self.assertTrue(tar_out.is_file())
            with tarfile.open(tar_out, "r") as tf:
                names = tf.getnames()
            self.assertIn("konos-archive/dump/mmcblk0_user_area.raw", names)
            self.assertIn("konos-archive/ota/update.upx", names)
            self.assertIn("konos-archive/ARCHIVE_MANIFEST.json", names)


if __name__ == "__main__":
    unittest.main()
