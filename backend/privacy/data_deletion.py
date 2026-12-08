from pathlib import Path


class DataDeletion:
    """Manage deletion of files and stored user data."""

    def file_exists(self, file_path):
        """Check whether a file exists."""
        return Path(file_path).is_file()

    def delete_file(self, file_path):
        """Delete a file if it exists."""
        path = Path(file_path)

        if not path.is_file():
            return False

        path.unlink()
        return True

    def delete_user_data(self, db):
        """Delete stored user records from the database."""
        from sqlalchemy import delete
        from backend.db.models import (
            Message,
            Conversation,
            Reminder,
            Task,
            UserSettings,
        )

        try:
            db.execute(delete(Message))
            db.execute(delete(Conversation))
            db.execute(delete(Reminder))
            db.execute(delete(Task))
            db.execute(delete(UserSettings))

            db.commit()
            return True

        except Exception:
            db.rollback()
            raise