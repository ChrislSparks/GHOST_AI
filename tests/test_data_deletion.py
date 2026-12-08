import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.privacy.data_deletion import DataDeletion


class TestDataDeletion(unittest.TestCase):

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.test_file = Path(self.temp_dir.name) / "test.txt"
        self.deletion = DataDeletion()

    # Test 1: Check an existing file
    def test_file_exists_true(self):
        self.test_file.write_text("Hello GHOST")
        self.assertTrue(self.deletion.file_exists(self.test_file))

    # Test 2: Check a missing file
    def test_file_exists_false(self):
        self.assertFalse(self.deletion.file_exists(self.test_file))

    # Test 3: Delete an existing file
    def test_delete_existing_file(self):
        self.test_file.write_text("Temporary data")
        self.assertTrue(self.deletion.delete_file(self.test_file))
        self.assertFalse(self.test_file.exists())

    # Test 4: Delete a missing file
    def test_delete_missing_file(self):
        self.assertFalse(self.deletion.delete_file(self.test_file))


if __name__ == "__main__":
    unittest.main()