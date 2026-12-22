import tempfile
import unittest
from pathlib import Path

from runtime_paths import seed_user_data


class SeedUserDataTests(unittest.TestCase):
    def test_copies_missing_resources_without_overwriting_user_data(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            bundled_root = root / "bundle"
            target_root = root / "profile"
            bundled_dataset = bundled_root / "data" / "raw" / "screen_time_data.csv"
            bundled_dataset.parent.mkdir(parents=True)
            bundled_dataset.write_text("bundled\n", encoding="utf-8")
            (bundled_root / "data" / "raw" / "starter.csv").write_text(
                "starter\n",
                encoding="utf-8",
            )
            (bundled_root / "sample_data.csv").write_text("demo\n", encoding="utf-8")

            existing_dataset = target_root / "data" / "raw" / "screen_time_data.csv"
            existing_dataset.parent.mkdir(parents=True)
            existing_dataset.write_text("user data\n", encoding="utf-8")

            seed_user_data(target_root, bundled_root)

            self.assertEqual(existing_dataset.read_text(encoding="utf-8"), "user data\n")
            self.assertEqual(
                (target_root / "data" / "raw" / "starter.csv").read_text(encoding="utf-8"),
                "starter\n",
            )
            self.assertEqual(
                (target_root / "sample_data.csv").read_text(encoding="utf-8"),
                "demo\n",
            )

    def test_reports_missing_bundled_data_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            with self.assertRaises(FileNotFoundError):
                seed_user_data(root / "profile", root / "bundle")


if __name__ == "__main__":
    unittest.main()
