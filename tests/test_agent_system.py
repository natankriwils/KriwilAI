"""Offline tests for Kriwil AI v0.4 planning and controlled tool execution."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import storage
from tools.builtin import build_default_registry, safe_calculate
from tools.registry import (
    ToolApprovalRequired,
    ToolDefinition,
    ToolRegistry,
    ToolValidationError,
    ToolExecutionError,
)
from core.executor import PlanExecutor
from core.planning import PlanningEngine, PlanningError
from core.task_understanding import understand_task


class TaskUnderstandingTests(unittest.TestCase):
    def test_identifies_calculation_and_single_step(self):
        result = understand_task("Hitung 125 dibagi 5")
        self.assertEqual(result.task_type, "calculation")
        self.assertEqual(result.complexity, "single_step")

    def test_identifies_multi_step_coding_task(self):
        result = understand_task(
            "Bantu debug program Python, perbaiki error, lalu susun pengujian dan dokumentasi proyek ini dari awal sampai selesai."
        )
        self.assertEqual(result.task_type, "coding")
        self.assertEqual(result.complexity, "multi_step")

    def test_rejects_empty_goal(self):
        with self.assertRaises(ValueError):
            understand_task("   ")

    def test_rejects_extremely_long_goal(self):
        with self.assertRaises(ValueError):
            understand_task("x" * 4001)


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_default_registry()

    def test_calculator_runs_basic_arithmetic(self):
        result = self.registry.execute(
            "calculator", {"expression": "(12 + 8) * 3 / 2"}
        )
        self.assertEqual(result["result"], 30)

    def test_calculator_rejects_python_execution(self):
        with self.assertRaises(ToolValidationError):
            safe_calculate("__import__('os').system('echo unsafe')")

    def test_calculator_rejects_zero_division(self):
        with self.assertRaises(ToolValidationError):
            safe_calculate("10 / 0")

    def test_registry_validates_required_and_extra_arguments(self):
        with self.assertRaises(ToolValidationError):
            self.registry.execute("calculator", {})
        with self.assertRaises(ToolValidationError):
            self.registry.execute(
                "calculator", {"expression": "1+1", "extra": True}
            )
        with self.assertRaises(ToolValidationError):
            self.registry.execute("current_time", [])

    def test_tool_requires_approval_when_configured(self):
        registry = ToolRegistry()
        registry.register(ToolDefinition(
            name="controlled_action",
            description="Test action",
            parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            handler=lambda: "done",
            requires_approval=True,
        ))
        with self.assertRaises(ToolApprovalRequired):
            registry.execute("controlled_action")
        self.assertEqual(registry.execute("controlled_action", approved=True), "done")

    def test_tool_output_must_be_json_serializable(self):
        registry = ToolRegistry()
        registry.register(ToolDefinition(
            name="bad_output", description="bad",
            parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            handler=lambda: {1, 2, 3}, requires_approval=False,
        ))
        with self.assertRaises(ToolExecutionError):
            registry.execute("bad_output")


    def test_workspace_write_tool_requires_approval(self):
        with tempfile.TemporaryDirectory() as workspace:
            registry = build_default_registry(workspace_root=workspace)
            arguments = {
                "path": "new.py",
                "content": "print('ok')\n",
                "expected_sha256": "NEW_FILE",
            }
            with self.assertRaises(ToolApprovalRequired):
                registry.execute("workspace_write_file", arguments)
            result = registry.execute("workspace_write_file", arguments, approved=True)
            self.assertEqual(result["operation"], "created")

    def test_workspace_tool_schema_rejects_unbounded_values(self):
        registry = build_default_registry()
        with self.assertRaises(ToolValidationError):
            registry.validate_arguments("workspace_compile_python", {"paths": []})
        with self.assertRaises(ToolValidationError):
            registry.validate_arguments("workspace_read_file", {"path": "x" * 241})

    def test_duplicate_tool_registration_rejected(self):
        tool = ToolDefinition(
            name="demo", description="demo", parameters={"type": "object", "properties": {}},
            handler=lambda: None,
        )
        registry = ToolRegistry()
        registry.register(tool)
        with self.assertRaises(ValueError):
            registry.register(tool)


class PlanningEngineTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_default_registry()

    def test_generates_valid_plan_using_registered_tool(self):
        payload = {
            "summary": "Hitung nilai yang diminta.",
            "steps": [{
                "id": "S1", "title": "Hitung ekspresi", "description": "Jalankan kalkulasi aritmetika.",
                "tool": "calculator", "arguments": {"expression": "4 * 7"}, "depends_on": [],
            }],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        plan = engine.create_plan("Hitung 4 dikali 7")
        self.assertEqual(plan["steps"][0]["tool"], "calculator")
        self.assertFalse(plan["steps"][0]["requires_approval"])
        self.assertEqual(plan["understanding"]["task_type"], "calculation")

    def test_rejects_tool_not_in_allowlist(self):
        payload = {
            "summary": "Do unsafe action.",
            "steps": [{
                "id": "S1", "title": "Run shell", "description": "Run a shell command.",
                "tool": "run_shell", "arguments": {"command": "dir"}, "depends_on": [],
            }],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        with self.assertRaises(PlanningError):
            engine.create_plan("Jalankan perintah terminal")

    def test_rejects_invalid_arguments_from_model(self):
        payload = {
            "summary": "Bad arguments.",
            "steps": [{
                "id": "S1", "title": "Hitung", "description": "Calculate.",
                "tool": "calculator", "arguments": {"command": "1+1"}, "depends_on": [],
            }],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        with self.assertRaises(PlanningError):
            engine.create_plan("Hitung 1 tambah 1")

    def test_parses_json_fence_and_leading_text(self):
        engine = PlanningEngine(self.registry, lambda messages, task: "unused")
        parsed = engine._parse_json('Berikut rencananya:\n```json\n{"summary":"ok","steps":[]}\n```')
        self.assertEqual(parsed["summary"], "ok")


    def test_plan_readiness_flags_all_manual_steps_without_approval(self):
        payload = {
            "summary": "Analisis kode manual.",
            "steps": [{"id": "S1", "title": "Buka source", "description": "Periksa file secara manual.", "tool": None, "arguments": {}, "depends_on": []}],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        plan = engine.create_plan("Periksa file yang belum didukung")
        self.assertEqual(plan["readiness"], "unsupported")
        self.assertEqual(plan["supported_steps"], 0)
        self.assertEqual(plan["manual_steps"], 1)
        self.assertFalse(plan["requires_approval"])

    def test_plan_readiness_flags_partially_supported_steps(self):
        payload = {
            "summary": "Sebagian bisa dijalankan.",
            "steps": [
                {"id": "S1", "title": "Hitung", "description": "Hitung nilai.", "tool": "calculator", "arguments": {"expression": "2+2"}, "depends_on": []},
                {"id": "S2", "title": "Dokumentasi", "description": "Tulis dokumentasi secara manual.", "tool": None, "arguments": {}, "depends_on": ["S1"]},
            ],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        plan = engine.create_plan("Hitung lalu dokumentasikan")
        self.assertEqual(plan["readiness"], "partial")
        self.assertEqual(plan["supported_steps"], 1)
        self.assertEqual(plan["manual_steps"], 1)
        self.assertTrue(plan["requires_approval"])


    def test_workspace_snapshot_uses_local_planning_route_by_default(self):
        captured = {}
        payload = {"summary": "Inspect file", "steps": [{
            "id": "S1", "title": "Read file", "description": "Read selected source file.",
            "tool": "workspace_read_file", "arguments": {"path": "main.py"}, "depends_on": [],
        }]}
        def generator(messages, task):
            captured["task"] = task
            return json.dumps(payload)
        with patch.dict("os.environ", {"KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT": "false"}, clear=False):
            plan = PlanningEngine(self.registry, generator).create_plan(
                "Inspect main.py", workspace_context="--- FILE main.py | SHA256 abc ---\nprint('ok')"
            )
        self.assertEqual(captured["task"], "planning_local")
        self.assertEqual(plan["steps"][0]["tool"], "workspace_read_file")

    def test_cloud_planning_for_workspace_snapshot_requires_explicit_opt_in(self):
        captured = {}
        payload = {"summary": "Inspect file", "steps": [{
            "id": "S1", "title": "Read file", "description": "Read selected source file.",
            "tool": "workspace_read_file", "arguments": {"path": "main.py"}, "depends_on": [],
        }]}
        def generator(messages, task):
            captured["task"] = task
            return json.dumps(payload)
        with patch.dict("os.environ", {"KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT": "true"}, clear=False):
            PlanningEngine(self.registry, generator).create_plan(
                "Inspect main.py", workspace_context="--- FILE main.py | SHA256 abc ---\nprint('ok')"
            )
        self.assertEqual(captured["task"], "planning")

    def test_rejects_forward_dependency(self):
        payload = {
            "summary": "Broken dependencies.",
            "steps": [
                {"id": "S1", "title": "First", "description": "First step.", "tool": None, "arguments": {}, "depends_on": ["S2"]},
                {"id": "S2", "title": "Second", "description": "Second step.", "tool": None, "arguments": {}, "depends_on": []},
            ],
        }
        engine = PlanningEngine(self.registry, lambda messages, task: json.dumps(payload))
        with self.assertRaises(PlanningError):
            engine.create_plan("Susun dua langkah")


class RouterPlanningTests(unittest.TestCase):
    def test_planning_task_uses_extended_token_budget(self):
        from types import SimpleNamespace
        from providers import model_router

        captured = {}
        def fake_completion(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])

        provider = {"name": "Gemini", "model": "gemini/test", "api_key": "fake-key", "free": True}
        with patch.object(model_router, "PROVIDERS", [provider]), patch.object(model_router, "completion", side_effect=fake_completion):
            result = model_router.generate_response([{"role": "user", "content": "plan"}], task="planning")

        self.assertEqual(result, "{}")
        self.assertEqual(captured["max_tokens"], 4096)


    def test_planning_local_bypasses_cloud_providers(self):
        from providers import model_router
        messages = [{"role": "user", "content": "inspect source"}]
        with patch.object(model_router, "generate_local_response", return_value="local plan") as local, \
             patch.object(model_router, "completion") as cloud:
            result = model_router.generate_response(messages, task="planning_local")
        self.assertEqual(result, "local plan")
        local.assert_called_once_with(messages, task="planning")
        cloud.assert_not_called()

    def test_planning_has_provider_priority(self):
        from providers.model_router import get_provider_priority
        self.assertEqual(get_provider_priority("planning"), ["Gemini", "FreeLLMAPI"])


class ExecutorTests(unittest.TestCase):
    def test_executor_runs_registered_tools_after_approval(self):
        registry = build_default_registry()
        plan = {"steps": [{
            "id": "S1", "tool": "calculator", "arguments": {"expression": "9 * 9"},
            "depends_on": [], "status": "pending", "result": None, "error": None,
        }]}
        result = PlanExecutor(registry).execute(plan, approved=True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["steps"][0]["result"]["result"], 81)

    def test_executor_marks_unsupported_steps_as_manual(self):
        registry = build_default_registry()
        plan = {"steps": [
            {"id": "S1", "tool": None, "arguments": {}, "depends_on": [], "status": "pending"},
            {"id": "S2", "tool": "calculator", "arguments": {"expression": "2+2"}, "depends_on": ["S1"], "status": "pending"},
        ]}
        result = PlanExecutor(registry).execute(plan, approved=True)
        self.assertEqual(result["status"], "manual_required")
        self.assertEqual(result["steps"][0]["status"], "manual_required")
        self.assertEqual(result["steps"][1]["status"], "blocked")


    def test_executor_evaluates_tool_reported_failure_and_continues_independent_steps(self):
        registry = ToolRegistry()
        registry.register(ToolDefinition(
            name="diagnostic_failure", description="Returns a failed diagnostic.",
            parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            handler=lambda: {"ok": False, "stderr": "syntax error"}, requires_approval=False,
        ))
        registry.register(ToolDefinition(
            name="diagnostic_success", description="Returns success.",
            parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            handler=lambda: {"ok": True, "stdout": "OK"}, requires_approval=False,
        ))
        plan = {"steps": [
            {"id": "S1", "tool": "diagnostic_failure", "arguments": {}, "depends_on": []},
            {"id": "S2", "tool": "diagnostic_success", "arguments": {}, "depends_on": ["S1"]},
            {"id": "S3", "tool": "diagnostic_success", "arguments": {}, "depends_on": []},
        ]}
        result = PlanExecutor(registry).execute(plan, approved=True)
        self.assertEqual(result["status"], "partially_completed")
        self.assertEqual([step["status"] for step in result["steps"]], ["failed", "blocked", "completed"])
        self.assertEqual(result["summary"], {"total": 3, "completed": 1, "failed": 1, "manual_required": 0, "blocked": 1})

    def test_executor_rejects_unapproved_execution(self):
        with self.assertRaises(ToolApprovalRequired):
            PlanExecutor(build_default_registry()).execute({"steps": []}, approved=False)


class PlanPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db_path = storage.DB_PATH
        storage.DB_PATH = Path(self.temp.name) / "agent_test.db"
        storage.init_db()

    def tearDown(self):
        storage.DB_PATH = self.original_db_path
        self.temp.cleanup()

    def test_plan_is_persisted_and_approval_executes_supported_steps(self):
        from core import agent as agent_module

        payload = {
            "summary": "Menghitung hasil sederhana.",
            "steps": [{
                "id": "S1", "title": "Hitung 6 dikali 7", "description": "Gunakan kalkulator aman.",
                "tool": "calculator", "arguments": {"expression": "6 * 7"}, "depends_on": [],
            }],
        }
        with patch.object(agent_module, "generate_response", return_value=json.dumps(payload)):
            agent = agent_module.KriwilAgent()
            record = agent.create_plan("Hitung 6 dikali 7")
            self.assertEqual(record["status"], "pending_approval")
            plan_id = record["id"]

            approved = agent.approve_plan(plan_id)
            self.assertEqual(approved["status"], "completed")
            self.assertEqual(approved["plan"]["steps"][0]["result"]["result"], 42)

            # A second agent instance sees the same persisted plan.
            another_agent = agent_module.KriwilAgent()
            restored = another_agent.get_plan(plan_id)
            self.assertEqual(restored["status"], "completed")
            self.assertEqual(restored["plan"]["steps"][0]["result"]["result"], 42)

    def test_rejected_plan_cannot_be_approved_later(self):
        from core import agent as agent_module

        payload = {
            "summary": "Rencana manual.",
            "steps": [{
                "id": "S1", "title": "Tinjau kebutuhan", "description": "Tindakan manual.",
                "tool": None, "arguments": {}, "depends_on": [],
            }],
        }
        with patch.object(agent_module, "generate_response", return_value=json.dumps(payload)):
            agent = agent_module.KriwilAgent()
            record = agent.create_plan("Susun rencana")
            self.assertEqual(record["status"], "manual_required")
            self.assertFalse(agent.reject_plan(record["id"]))
            rejected = agent.approve_plan(record["id"])
            self.assertIn("error", rejected)
            self.assertEqual(agent.get_plan(record["id"])["status"], "manual_required")


    def test_partial_plan_is_saved_as_partially_approvable_and_executes_supported_steps(self):
        from core import agent as agent_module

        payload = {
            "summary": "Kalkulasi dengan langkah manual tambahan.",
            "steps": [
                {"id": "S1", "title": "Hitung", "description": "Kalkulasi sederhana.", "tool": "calculator", "arguments": {"expression": "3 * 7"}, "depends_on": []},
                {"id": "S2", "title": "Tinjau hasil", "description": "Tinjau secara manual.", "tool": None, "arguments": {}, "depends_on": ["S1"]},
            ],
        }
        with patch.object(agent_module, "generate_response", return_value=json.dumps(payload)):
            agent = agent_module.KriwilAgent()
            record = agent.create_plan("Hitung 3 kali 7 lalu minta peninjauan manual")
            self.assertEqual(record["status"], "pending_approval_partial")
            approved = agent.approve_plan(record["id"])
            self.assertEqual(approved["status"], "partially_completed")
            self.assertEqual(approved["plan"]["steps"][0]["result"]["result"], 21)
            self.assertEqual(approved["plan"]["steps"][1]["status"], "manual_required")
            self.assertEqual(approved["plan"]["execution_summary"]["completed"], 1)

    def test_agent_plans_table_has_session_foreign_key(self):
        with storage.get_connection() as db:
            rows = db.execute("PRAGMA foreign_key_list(agent_plans)").fetchall()
        self.assertTrue(any(row["table"] == "sessions" and row["on_delete"] == "SET NULL" for row in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)
