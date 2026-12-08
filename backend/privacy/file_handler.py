from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


class FileHandler:
    """Manage temporary files for a user session."""

    def __init__(self):
        self._temp_dir = TemporaryDirectory(prefix="ghost_")
        self.upload_dir = Path(self._temp_dir.name)

    def save_file(self, filename, content):
        """Save an uploaded file temporarily."""
        safe_name = Path(filename).name
        file_path = self.upload_dir / f"{uuid4().hex}_{safe_name}"

        file_path.write_bytes(content)
        return file_path

    def list_files(self):
        """Return all temporary files."""
        if not self.upload_dir.exists():
            return []

        return [
            path for path in self.upload_dir.iterdir()
            if path.is_file()
        ]

    def cleanup(self):
        """Delete all temporary session files."""
        self._temp_dir.cleanup()