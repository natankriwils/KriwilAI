"""Regression tests for the v0.3 memory intelligence layer."""
import tempfile
import unittest
import sys
import types
from datetime import datetime
from pathlib import Path

from memory import storage
from memory.intelligence import (
    rank_memories,
    related_memories,
    find_potential_conflicts,
    find_stale_memories,
)
from memory.manager import MemoryManager

# The agent router is mocked in these tests; no provider SDK is required.
try:
    import litellm  # noqa: F401
except ModuleNotFoundError:
    stub = types.ModuleType("litellm")
    stub.completion = lambda **kwargs: None
    sys.modules["litellm"] = stub
from core import agent as agent_module


class MemoryIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = storage.DB_PATH
        storage.DB_PATH = Path(self.temp.name) / "intelligence.db"
        storage.init_db()

    def tearDown(self):
        storage.DB_PATH = self.original
        self.temp.cleanup()

    def test_retrieval_ranks_exact_topic_above_weak_overlap(self):
        memories = [
            {"id": 1, "category": "project", "content": "Kriwil AI menggunakan Python dan SQLite untuk memori jangka panjang.", "importance": 3},
            {"id": 2, "category": "preferences", "content": "Pengguna menyukai musik dan film dokumenter.", "importance": 5},
            {"id": 3, "category": "project", "content": "Proyek Python lain membahas pengolahan data.", "importance": 4},
        ]
        results = rank_memories("Kriwil AI SQLite memori jangka panjang", memories, limit=3)
        self.assertEqual(results[0]["id"], 1)
        self.assertIn("sqlite", results[0]["_matched_terms"])


    def test_recently_used_memory_gets_small_recency_preference(self):
        now = datetime(2026, 12, 30, 12, 0, 0)
        memories = [
            {"id": 1, "category": "project", "content": "Kriwil AI menggunakan Python dan SQLite.", "importance": 3, "updated_at": "2026-01-01 00:00:00"},
            {"id": 2, "category": "project", "content": "Kriwil AI menggunakan Python dan SQLite.", "importance": 3, "updated_at": "2026-12-20 00:00:00"},
        ]
        results = rank_memories("Kriwil AI Python SQLite", memories, limit=2, now=now)
        self.assertEqual(results[0]["id"], 2)

    def test_retrieval_ignores_empty_or_stopword_only_query(self):
        memories = [{"id": 1, "category": "project", "content": "Kriwil menggunakan Python."}]
        self.assertEqual(rank_memories("dan untuk yang", memories), [])
        self.assertEqual(rank_memories("", memories), [])

    def test_retrieval_handles_missing_metadata(self):
        results = rank_memories("Kriwil Python", [{"id": 1, "content": "Kriwil dibuat memakai Python"}])
        self.assertEqual(len(results), 1)

    def test_context_is_bounded_by_character_budget(self):
        storage.save_memory("project", "Kriwil AI menggunakan Python dan SQLite untuk sistem memori jangka panjang.")
        storage.save_memory("project", "Kriwil AI memiliki sistem routing provider untuk Python dan SQLite.")
        manager = MemoryManager()
        context = manager.build_context("Kriwil AI Python SQLite", max_memories=5, max_chars=115)
        self.assertLessEqual(len(context), 115)
        self.assertNotEqual(context, "Tidak ada ingatan yang relevan.")

    def test_related_memories_exclude_self_and_weak_matches(self):
        memories = [
            {"id": 1, "category": "project", "content": "Kriwil AI menggunakan Python untuk memori jangka panjang."},
            {"id": 2, "category": "project", "content": "Kriwil AI memakai Python untuk sistem routing."},
            {"id": 3, "category": "profile", "content": "Pengguna menyukai musik klasik."},
        ]
        results = related_memories(1, memories)
        self.assertEqual([item["id"] for item in results], [2])
        self.assertNotIn(1, [item["id"] for item in results])

    def test_potential_negation_conflict_is_flagged_for_review(self):
        memories = [
            {"id": 1, "category": "preferences", "content": "Kriwil AI menggunakan bahasa Indonesia sebagai bahasa utama."},
            {"id": 2, "category": "preferences", "content": "Kriwil AI tidak menggunakan bahasa Indonesia sebagai bahasa utama."},
        ]
        conflicts = find_potential_conflicts(memories)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("negasi", conflicts[0]["reason"])

    def test_potential_numeric_conflict_is_flagged_for_review(self):
        memories = [
            {"id": 1, "category": "profile", "content": "Laptop memiliki RAM 16 GB."},
            {"id": 2, "category": "profile", "content": "Laptop memiliki RAM 32 GB."},
        ]
        conflicts = find_potential_conflicts(memories)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("angka", conflicts[0]["reason"])

    def test_unrelated_categories_are_not_compared_as_conflicts(self):
        memories = [
            {"id": 1, "category": "project", "content": "Kriwil menggunakan Python."},
            {"id": 2, "category": "preferences", "content": "Kriwil tidak menggunakan Python."},
        ]
        self.assertEqual(find_potential_conflicts(memories), [])

    def test_stale_detection_is_read_only_and_uses_latest_activity(self):
        now = datetime(2026, 12, 30, 12, 0, 0)
        memories = [
            {"id": 1, "category": "project", "content": "Memori lama", "status": "active", "created_at": "2026-01-01 00:00:00"},
            {"id": 2, "category": "project", "content": "Memori baru diakses", "status": "active", "created_at": "2026-01-01 00:00:00", "last_accessed_at": "2026-12-01 00:00:00"},
            {"id": 3, "category": "project", "content": "Arsip", "status": "archived", "created_at": "2025-01-01 00:00:00"},
        ]
        stale = find_stale_memories(memories, days=90, now=now)
        self.assertEqual([item["id"] for item in stale], [1])
        self.assertEqual(memories[0]["status"], "active")


    def test_agent_injects_retrieved_memory_into_system_context(self):
        storage.save_memory(
            "project",
            "Kriwil AI dikembangkan menggunakan Python dan SQLite.",
        )
        with unittest.mock.patch.object(agent_module, "generate_response", return_value="Jawaban uji."), \
             unittest.mock.patch.object(agent_module, "extract_memories", return_value={"new_memories": [], "updates": [], "warnings": []}):
            agent = agent_module.KriwilAgent()
            response = agent.chat("Teknologi apa yang digunakan Kriwil AI?")

        self.assertEqual(response, "Jawaban uji.")
        self.assertIn("Python dan SQLite", agent.messages[0]["content"])

    def test_stale_days_are_validated(self):
        with self.assertRaises(ValueError):
            find_stale_memories([], days=0)
        with self.assertRaises(ValueError):
            find_stale_memories([], days="invalid")

    def test_manager_recall_touches_only_selected_memories(self):
        first = storage.save_memory("project", "Kriwil AI menggunakan Python dan SQLite.")
        second = storage.save_memory("preferences", "Pengguna menyukai musik klasik dan film.")
        results = MemoryManager().recall_relevant("Kriwil AI Python SQLite", limit=1)
        self.assertEqual([item["id"] for item in results], [first])
        self.assertIsNotNone(storage.get_memory(first)["last_accessed_at"])
        # The unrelated memory's last-access field remains untouched.
        self.assertIsNone(storage.get_memory(second)["last_accessed_at"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
