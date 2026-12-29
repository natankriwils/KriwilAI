"""Isolated regression tests for Memory System v0.2.2."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import storage
from memory.dedup import is_near_duplicate, is_valid_update

# Unit tests mock the model call; provide a minimal import stub when LiteLLM is absent.
import sys
import types
try:
    import litellm  # noqa: F401
except ModuleNotFoundError:
    stub = types.ModuleType("litellm")
    stub.completion = lambda **kwargs: None
    sys.modules["litellm"] = stub
from memory import extractor


class MemorySystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = storage.DB_PATH
        storage.DB_PATH = Path(self.temp.name) / "test.db"
        storage.init_db()

    def tearDown(self):
        storage.DB_PATH = self.original
        self.temp.cleanup()

    def test_proposal_archive_restore_and_version(self):
        memory_id = storage.save_memory("project", "Kriwil AI menggunakan Python.")
        self.assertTrue(storage.archive_memory(memory_id))
        self.assertEqual(storage.get_memory(memory_id)["status"], "archived")
        self.assertTrue(storage.restore_memory(memory_id))
        self.assertTrue(storage.propose_memory("goals", "Kriwil AI memiliki memori jangka panjang."))
        pending_id = storage.load_pending_memories()[0]["id"]
        self.assertIs(storage.approve_memory(pending_id), True)
        self.assertTrue(storage.propose_memory_update(memory_id, "project", "Kriwil AI menggunakan Python dan menyimpan memori jangka panjang."))
        update_id = storage.load_pending_updates()[0]["id"]
        self.assertIs(storage.approve_memory_update(update_id), True)
        self.assertEqual(len(storage.get_memory_versions(memory_id)), 1)

    def test_exact_duplicate_proposal_blocked(self):
        storage.save_memory("project", "Kriwil AI menggunakan Python.")
        self.assertFalse(storage.propose_memory("project", "Kriwil AI menggunakan Python."))

    def test_near_duplicate_paraphrase_blocked(self):
        storage.save_memory("preferences", "Pengguna menginginkan respons yang natural dan santai.")
        self.assertFalse(storage.propose_memory("preferences", "Pengguna menginginkan respons natural dan santai."))
        self.assertTrue(is_near_duplicate("Kriwil AI menggunakan Python untuk proyek personal.", "Kriwil AI menggunakan Python untuk proyek personal"))

    def test_session_persistence(self):
        session_id = storage.create_session("Tes")
        storage.save_exchange("halo", "hai", session_id)
        self.assertEqual(len(storage.load_messages(session_id=session_id)), 2)

    def test_delete_memory_cascades_related_rows(self):
        memory_id = storage.save_memory("project", "Kriwil AI menggunakan Python.")
        self.assertTrue(storage.propose_memory_update(memory_id, "project", "Kriwil AI menggunakan Python dan sistem memori jangka panjang."))
        update_id = storage.load_pending_updates()[0]["id"]
        with storage.get_connection() as db:
            db.execute("INSERT INTO memory_versions(memory_id,old_category,old_content,new_category,new_content) VALUES(?,?,?,?,?)", (memory_id, "project", "old", "project", "new"))
        self.assertTrue(storage.delete_memory(memory_id))
        self.assertIsNone(storage.get_memory(memory_id))
        self.assertEqual(storage.load_pending_updates(), [])
        self.assertEqual(storage.get_memory_versions(memory_id), [])
        self.assertFalse(storage.delete_memory(memory_id))
        with storage.get_connection() as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_foreign_key_cascade_is_declared(self):
        with storage.get_connection() as db:
            for table in ("pending_memory_updates", "memory_versions"):
                rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
                self.assertTrue(any(row["table"] == "memories" and row["on_delete"] == "CASCADE" for row in rows))

    def test_stats_and_archive_counts(self):
        memory_id = storage.save_memory("project", "Kriwil AI menggunakan Python.")
        self.assertTrue(storage.archive_memory(memory_id))
        stats = storage.memory_stats()
        self.assertEqual(stats["active"], 0)
        self.assertEqual(stats["archived"], 1)

    def test_update_validation_rejects_unrelated_or_category_change(self):
        old = {"category": "project", "content": "Kriwil AI dikembangkan menggunakan Python."}
        self.assertFalse(is_valid_update(old["category"], old["content"], "profile", "Pengguna menyukai musik."))
        self.assertFalse(is_valid_update(old["category"], old["content"], "project", "Laptop ASUS digunakan untuk kuliah."))
        self.assertTrue(is_valid_update(old["category"], old["content"], "project", "Kriwil AI dikembangkan menggunakan Python dan memiliki memori."))

    def test_update_rejects_duplicate_of_another_memory(self):
        first = storage.save_memory("project", "Kriwil AI dibuat dengan Python dan memiliki memori jangka panjang.")
        storage.save_memory("project", "Sistem Kriwil AI dikembangkan memakai Python untuk memori jangka panjang.")
        self.assertFalse(storage.propose_memory_update(first, "project", "Sistem Kriwil AI dikembangkan memakai Python untuk memori jangka panjang."))

    def test_extractor_rejects_malformed_response(self):
        with patch.object(extractor, "generate_response", return_value="not json"):
            with self.assertRaises(ValueError):
                extractor.extract_memories("Saya sedang mengembangkan Kriwil AI.")

    def test_extractor_reports_invalid_items_and_keeps_valid_item(self):
        payload = '{"new_memories":[{"category":"project","content":"Proyek Kriwil AI memakai Python dan SQLite."},{"category":"unknown","content":"bad"}],"updates":[]}'
        with patch.object(extractor, "generate_response", return_value=payload):
            result = extractor.extract_memories("Saya mengembangkan Kriwil AI dengan Python dan SQLite.")
        self.assertEqual(len(result["new_memories"]), 1)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(len(storage.load_pending_memories()), 1)

    
    def test_legacy_child_tables_migrate_to_cascade_foreign_keys(self):
        # Replace the test DB with a representative pre-v0.2.2 schema.
        legacy_path = Path(self.temp.name) / "legacy.db"

        db = sqlite3.connect(legacy_path)
        try:
            db.executescript("""
                CREATE TABLE memories(
                    id INTEGER PRIMARY KEY,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    importance INTEGER NOT NULL DEFAULT 3,
                    status TEXT NOT NULL DEFAULT 'active',
                    source_session_id INTEGER,
                    updated_at TIMESTAMP,
                    last_accessed_at TIMESTAMP
                );
                CREATE TABLE pending_memory_updates(
                    id INTEGER PRIMARY KEY,
                    memory_id INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE memory_versions(
                    id INTEGER PRIMARY KEY,
                    memory_id INTEGER NOT NULL,
                    old_category TEXT NOT NULL,
                    old_content TEXT NOT NULL,
                    new_category TEXT NOT NULL,
                    new_content TEXT NOT NULL,
                    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO memories(id,category,content)
                    VALUES(9,'project','Legacy Kriwil memory');
                INSERT INTO pending_memory_updates(id,memory_id,category,content)
                    VALUES(3,9,'project','Legacy update');
                INSERT INTO memory_versions(
                    id,memory_id,old_category,old_content,new_category,new_content
                ) VALUES(4,9,'project','old','project','new');
            """)
            db.commit()
        finally:
            db.close()

        storage.DB_PATH = legacy_path
        storage.init_db()

        with storage.get_connection() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM pending_memory_updates").fetchone()[0],
                1
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM memory_versions").fetchone()[0],
                1
            )
            self.assertTrue(any(
                row["on_delete"] == "CASCADE"
                for row in db.execute("PRAGMA foreign_key_list(memory_versions)")
            ))

            db.execute("DELETE FROM memories WHERE id=9")

            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM pending_memory_updates").fetchone()[0],
                0
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM memory_versions").fetchone()[0],
                0
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)
