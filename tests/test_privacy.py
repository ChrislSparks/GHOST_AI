import unittest

from backend.privacy.file_handler import FileHandler


class TestPrivacy(unittest.TestCase):

    def setUp(self):
        self.handler = FileHandler()
        self.addCleanup(self.handler.cleanup)

    def test_save_file(self):
        path = self.handler.save_file(
            "test.txt", b"Hello GHOST"
        )
        self.assertTrue(path.exists())
        self.assertEqual(path.read_bytes(), b"Hello GHOST")

    def test_list_files(self):
        self.handler.save_file("first.txt", b"First")
        self.handler.save_file("second.txt", b"Second")

        self.assertEqual(len(self.handler.list_files()), 2)

    def test_cleanup(self):
        path = self.handler.save_file(
            "private.txt", b"Private data"
        )

        self.handler.cleanup()

        self.assertFalse(path.exists())
        self.assertFalse(self.handler.upload_dir.exists())

    def test_unique_filenames(self):
        first = self.handler.save_file("test.txt", b"First")
        second = self.handler.save_file("test.txt", b"Second")

        self.assertNotEqual(first, second)

    def test_empty_directory(self):
        self.assertEqual(self.handler.list_files(), [])

    def test_safe_filename(self):
        path = self.handler.save_file(
            "../../private.txt", b"Private data"
        )

        self.assertEqual(path.parent, self.handler.upload_dir)

class TestDatabasePrivacy(unittest.TestCase):

    def test_delete_user_data(self):
        from datetime import datetime
        from sqlalchemy import create_engine, select
        from sqlalchemy.orm import Session
        from backend.db.database import Base
        from backend.db.models import (
            Conversation,
            Message,
            Reminder,
            Task,
            UserSettings,
        )
        from backend.privacy.data_deletion import DataDeletion

        engine = create_engine("sqlite:///:memory:")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)

        with Session(engine) as db:
            conversation = Conversation(title="Private chat")
            db.add(conversation)
            db.flush()

            db.add_all([
                Message(
                    conversation_id=conversation.id,
                    role="user",
                    content="Private message"
                ),
                Reminder(
                    message="Private reminder",
                    remind_at=datetime(2030, 1, 1)
                ),
                Task(
                    title="Private task",
                    action="test"
                ),
                UserSettings(display_name="Test User")
            ])

            db.commit()

            models = [
                Message,
                Conversation,
                Reminder,
                Task,
                UserSettings,
            ]

            for model in models:
                self.assertEqual(
                    len(db.scalars(select(model)).all()), 1
                )

            deletion = DataDeletion()
            self.assertTrue(deletion.delete_user_data(db))

            for model in models:
                self.assertEqual(
                    len(db.scalars(select(model)).all()), 0
                )


if __name__ == "__main__":
    unittest.main()