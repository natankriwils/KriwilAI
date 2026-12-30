"""Workspace confinement, file safety, and bounded diagnostics tests."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.workspace import (
    build_workspace_context,
    compile_workspace_python,
    list_workspace_files,
    read_workspace_file,
    run_workspace_tests,
    write_workspace_file,
)
from tools.registry import ToolValidationError


class WorkspaceToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "src").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "main.py").write_bytes(b"print('hello')\n")
        (self.root / "src" / "module.py").write_text("VALUE = 42\n", encoding="utf-8")
        (self.root / ".env").write_text("SECRET=fake\n", encoding="utf-8")
        (self.root / "database").mkdir()
        (self.root / "database" / "kriwil.db").write_bytes(b"private")
        (self.root / ".venv").mkdir()
        (self.root / ".venv" / "ignored.py").write_text("pass\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_listing_hides_sensitive_and_virtual_environment_paths(self):
        result = list_workspace_files(workspace_root=self.root)
        listed = {item["path"] for item in result["items"]}
        self.assertIn("main.py", listed)
        self.assertIn("src", listed)
        self.assertNotIn(".env", listed)
        self.assertNotIn("database", listed)
        self.assertNotIn(".venv", listed)

    def test_read_returns_content_and_sha256(self):
        result = read_workspace_file("main.py", workspace_root=self.root)
        self.assertIn("print('hello')", result["content"])
        self.assertEqual(result["sha256"], hashlib.sha256(b"print('hello')\n").hexdigest())
        self.assertFalse(result["truncated"])

    def test_read_rejects_traversal_and_secret_files(self):
        with self.assertRaises(ToolValidationError):
            read_workspace_file("../outside.txt", workspace_root=self.root)
        with self.assertRaises(ToolValidationError):
            read_workspace_file(".env", workspace_root=self.root)
        with self.assertRaises(ToolValidationError):
            read_workspace_file("database/kriwil.db", workspace_root=self.root)

    def test_write_new_file_requires_new_file_marker(self):
        result = write_workspace_file(
            "src/new_module.py", "VALUE = 5\n", "NEW_FILE", workspace_root=self.root
        )
        self.assertEqual(result["operation"], "created")
        self.assertEqual((self.root / "src" / "new_module.py").read_text(encoding="utf-8"), "VALUE = 5\n")

    def test_write_existing_file_requires_current_hash(self):
        source = self.root / "main.py"
        current_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        result = write_workspace_file(
            "main.py", "print('updated')\n", current_hash, workspace_root=self.root
        )
        self.assertEqual(result["operation"], "updated")
        with self.assertRaises(ToolValidationError):
            write_workspace_file("main.py", "print('stale')\n", current_hash, workspace_root=self.root)

    def test_write_rejects_secret_paths_and_traversal(self):
        with self.assertRaises(ToolValidationError):
            write_workspace_file(".env", "SECRET=x", "NEW_FILE", workspace_root=self.root)
        with self.assertRaises(ToolValidationError):
            write_workspace_file("../outside.py", "pass", "NEW_FILE", workspace_root=self.root)

    def test_compile_runs_only_py_compile_for_workspace_python_files(self):
        result = compile_workspace_python(["main.py", "src/module.py"], workspace_root=self.root)
        self.assertTrue(result["ok"], result)
        with self.assertRaises(ToolValidationError):
            compile_workspace_python([".env"], workspace_root=self.root)

    def test_unittest_discovery_is_limited_to_tests_directory(self):
        (self.root / "tests" / "test_sample.py").write_text(
            "import unittest\nclass Sample(unittest.TestCase):\n def test_ok(self): self.assertEqual(2 + 2, 4)\n",
            encoding="utf-8",
        )
        result = run_workspace_tests(workspace_root=self.root, timeout_seconds=30)
        self.assertTrue(result["ok"], result)
        with self.assertRaises(ToolValidationError):
            run_workspace_tests(test_dir="src", workspace_root=self.root)


    def test_overwrite_creates_recoverable_backup(self):
        source = self.root / "main.py"
        current_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        result = write_workspace_file(
            "main.py", "print('new')\n", current_hash, workspace_root=self.root
        )
        backup = self.root / result["backup_path"]
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_text(encoding="utf-8"), "print('hello')\n")

    def test_symlink_cannot_escape_workspace(self):
        outside = Path(self.temp.name).parent / (Path(self.temp.name).name + "_outside.txt")
        outside.write_text("outside", encoding="utf-8")
        link = self.root / "outside_link.txt"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink tidak diizinkan pada lingkungan pengujian ini.")
        try:
            with self.assertRaises(ToolValidationError):
                read_workspace_file("outside_link.txt", workspace_root=self.root)
        finally:
            outside.unlink(missing_ok=True)

    def test_context_includes_named_file_snapshot_and_hash_but_not_secrets(self):
        context = build_workspace_context("Buka dan cek main.py", workspace_root=self.root)
        self.assertIn("FILE main.py", context)
        self.assertIn("SHA256", context)
        self.assertIn("print('hello')", context)
        self.assertNotIn("SECRET=fake", context)


if __name__ == "__main__":
    unittest.main(verbosity=2)

class AgentWorkspaceIntegrationTests(unittest.TestCase):
    def test_workspace_edit_is_not_applied_until_plan_approval(self):
        import json
        import os
        from unittest.mock import patch
        from memory import storage
        from core import agent as agent_module

        with tempfile.TemporaryDirectory() as workspace, tempfile.TemporaryDirectory() as db_dir:
            root = Path(workspace)
            target = root / "main.py"
            original_content = "VALUE = 1\n"
            target.write_text(original_content, encoding="utf-8")
            expected_hash = hashlib.sha256(target.read_bytes()).hexdigest()
            payload = {
                "summary": "Memperbarui konstanta proyek.",
                "steps": [{
                    "id": "S1",
                    "title": "Perbarui main.py",
                    "description": "Mengubah nilai konstanta setelah konteks file diperiksa.",
                    "tool": "workspace_write_file",
                    "arguments": {
                        "path": "main.py",
                        "content": "VALUE = 2\n",
                        "expected_sha256": expected_hash,
                    },
                    "depends_on": [],
                }],
            }
            old_db_path = storage.DB_PATH
            storage.DB_PATH = Path(db_dir) / "agent_workspace_test.db"
            try:
                with patch.dict(os.environ, {"KRIWIL_WORKSPACE": workspace, "KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT": "false"}, clear=False), \
                     patch.object(agent_module, "generate_response", return_value=json.dumps(payload)):
                    agent = agent_module.KriwilAgent()
                    record = agent.create_plan("Ubah main.py menjadi VALUE 2")
                    self.assertEqual(record["status"], "pending_approval")
                    self.assertEqual(target.read_text(encoding="utf-8"), original_content)
                    approved = agent.approve_plan(record["id"])
                    self.assertEqual(approved["status"], "completed")
                    self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 2\n")
                    backup_path = approved["plan"]["steps"][0]["result"]["backup_path"]
                    self.assertTrue((root / backup_path).is_file())
            finally:
                storage.DB_PATH = old_db_path
