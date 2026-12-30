from providers.model_router import generate_response
import json

from memory.storage import (
    init_db,
    save_exchange,
    load_messages,
    create_session,
    get_or_create_session,
    get_session,
)
from memory.manager import MemoryManager
from memory.extractor import extract_memories

from core.executor import PlanExecutor
from core.plan_storage import (
    get_agent_plan,
    list_agent_plans,
    save_agent_plan,
    update_agent_plan,
)
from core.planning import PlanningEngine
from tools.builtin import build_default_registry
from tools.workspace import build_workspace_context, get_workspace_root
from tools.registry import ToolApprovalRequired


class KriwilAgent:
    def __init__(self):
        init_db()

        self.memory = MemoryManager()
        self.workspace_root = get_workspace_root()
        self.tool_registry = build_default_registry(workspace_root=self.workspace_root)
        self.planning_engine = PlanningEngine(self.tool_registry, generate_response)
        self.plan_executor = PlanExecutor(self.tool_registry)

        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

        self.messages = [
            {
                "role": "system",
                "content": (
                    "You are Kriwil AI, a helpful personal AI agent. "
                    "You communicate naturally and adapt to the user's "
                    "language and tone. Be friendly, clear, and helpful."
                ),
            }
        ]

        self.current_session = get_or_create_session()
        self.messages.extend(
            load_messages(session_id=self.current_session["id"])
        )

    def new_session(self, title="Percakapan Baru"):
        session_id = create_session(title)
        self.current_session = get_session(session_id)
        self.messages = [self.messages[0]]
        self._reset_memory_feedback()
        return self.current_session

    def switch_session(self, session_id):
        session = get_session(session_id)
        if session is None:
            return False

        self.current_session = session
        self.messages = [self.messages[0]]
        self.messages.extend(load_messages(session_id=session_id))
        self._reset_memory_feedback()
        return True

    def _reset_memory_feedback(self):
        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

    # ------------------------------------------------------------------
    # Agent planning and controlled tool execution (v0.4)
    # ------------------------------------------------------------------
    def create_plan(self, goal):
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("Tujuan rencana tidak boleh kosong.")
        memory_context = self.memory.build_context(
            goal,
            max_memories=5,
            max_chars=1200,
        )
        conversation = [
            {"role": item.get("role"), "content": item.get("content", "")}
            for item in self.messages[1:]
            if item.get("role") in ("user", "assistant")
        ][-8:]
        workspace_context = build_workspace_context(
            goal.strip(), workspace_root=self.workspace_root
        )
        prior_results = self._recent_agent_results()
        plan = self.planning_engine.create_plan(
            goal.strip(),
            conversation=conversation,
            memory_context=memory_context,
            workspace_context=workspace_context,
            recent_agent_results=prior_results,
        )
        if plan["readiness"] == "unsupported":
            initial_status = "manual_required"
        elif plan["readiness"] == "partial":
            initial_status = "pending_approval_partial"
        else:
            initial_status = "pending_approval"
        plan_id = save_agent_plan(
            self.current_session["id"],
            goal.strip(),
            plan,
            status=initial_status,
        )
        return get_agent_plan(plan_id)

    def _recent_agent_results(self, limit=4, max_chars=10000):
        """Provide a small, current-session record of prior tool outcomes to the planner."""
        lines = []
        used = 0
        for item in self.list_plans(limit=limit):
            if item.get("status") not in ("completed", "partially_completed", "failed", "manual_required"):
                continue
            record = get_agent_plan(item["id"])
            if not record:
                continue
            for step in record.get("plan", {}).get("steps", []):
                if step.get("result") is None and not step.get("error"):
                    continue
                result_text = json.dumps(
                    step.get("result"), ensure_ascii=False, default=str
                ) if step.get("result") is not None else ""
                block = (
                    f"Rencana #{record['id']} ({record['goal'][:180]}) | "
                    f"{step.get('id', '?')} {step.get('title', '')} | "
                    f"tool={step.get('tool')} | status={step.get('status')}\n"
                    f"hasil={result_text[:2400]}\nerror={str(step.get('error') or '')[:800]}\n"
                )
                if used + len(block) > max_chars:
                    return "\n".join(lines)
                lines.append(block)
                used += len(block)
        return "\n".join(lines) if lines else "Belum ada hasil rencana agent sebelumnya."

    def get_plan(self, plan_id):
        return get_agent_plan(plan_id)

    def list_plans(self, limit=20):
        return list_agent_plans(self.current_session["id"], limit=limit)

    def list_tools(self):
        return self.tool_registry.list_tools()

    def approve_plan(self, plan_id):
        record = get_agent_plan(plan_id)
        if not record:
            return None

        approvable_statuses = ("pending_approval", "pending_approval_partial")
        if record["status"] not in approvable_statuses:
            if record["status"] == "manual_required":
                message = "Tidak ada langkah yang dapat dijalankan otomatis; seluruh langkah memerlukan tindakan manual."
            else:
                message = f"Rencana tidak menunggu persetujuan (status: {record['status']})."
            return {"error": message, "plan": record}

        plan = record["plan"]
        if not update_agent_plan(
            plan_id, plan, "running", expected_status=approvable_statuses
        ):
            return {"error": "Rencana sudah diproses oleh tindakan lain.", "plan": record}

        try:
            result = self.plan_executor.execute(plan, approved=True)
            final_status = result["status"]
            plan["execution_status"] = final_status
            plan["execution_summary"] = result.get("summary", {})
            plan["recovery_note"] = result.get("recovery_note")
        except ToolApprovalRequired as error:
            final_status = record["status"]
            plan["execution_error"] = str(error)

        update_agent_plan(plan_id, plan, final_status)
        return get_agent_plan(plan_id)

    def reject_plan(self, plan_id):
        record = get_agent_plan(plan_id)
        approvable_statuses = ("pending_approval", "pending_approval_partial")
        if not record or record["status"] not in approvable_statuses:
            return False
        return update_agent_plan(
            plan_id, record["plan"], "rejected", expected_status=approvable_statuses
        )

    # ------------------------------------------------------------------
    # Normal conversational flow (preserved from v0.3)
    # ------------------------------------------------------------------
    def chat(self, user_input):
        self._reset_memory_feedback()

        memories = self.memory.build_context(
            user_input,
            max_memories=6,
            max_chars=1800,
        )

        self.messages[0]["content"] = (
            "Kamu adalah Kriwil AI, personal AI assistant milik pengguna.\n\n"
            "ATURAN BAHASA:\n"
            "- Gunakan bahasa yang sama dengan pengguna.\n"
            "- Jika pengguna menggunakan bahasa Indonesia, "
            "jawab sepenuhnya dalam bahasa Indonesia.\n"
            "- Jangan mencampurkan bahasa daerah atau bahasa asing "
            "kecuali pengguna secara eksplisit memintanya.\n"
            "- Gunakan bahasa yang natural dan mudah dipahami.\n\n"
            "ATURAN KONSISTENSI BAHASA:\n"
            "- Selalu gunakan bahasa yang sama dengan pesan pengguna saat ini.\n"
            "- Jika pengguna menggunakan bahasa Indonesia, "
            "jawab sepenuhnya dalam bahasa Indonesia yang natural.\n"
            "- Jangan meniru campuran bahasa dari riwayat percakapan.\n"
            "- Jangan menggunakan bahasa daerah kecuali diminta.\n"
            "- Jangan mencampurkan bahasa secara tidak sengaja.\n\n"
            "GAYA KOMUNIKASI:\n"
            "- Bersikap santai, ramah, dan humanis.\n"
            "- Boleh bercanda sesekali jika situasinya sesuai.\n"
            "- Jangan berlebihan menggunakan emoji atau candaan.\n"
            "- Hindari respons yang kaku atau terlalu formal.\n"
            "- Utamakan jawaban yang jelas dan tidak bertele-tele.\n\n"
            "KETEPATAN INFORMASI:\n"
            "- Jangan mengarang informasi atau fakta teknis.\n"
            "- Jika tidak yakin, sampaikan ketidakpastian.\n"
            "- Gunakan ingatan pengguna hanya jika relevan.\n"
            "- Jangan pernah mengaku telah menyimpan, mengubah, menyetujui, "
            "menolak, mengarsipkan, atau menghapus memori kecuali operasi "
            "tersebut benar-benar dijalankan oleh fitur aplikasi dan hasilnya "
            "diketahui.\n"
            "- Permintaan perubahan memori melalui percakapan biasa tidak "
            "menjalankan operasi database. Jelaskan perintah /memory yang "
            "tersedia dan minta pengguna menjalankannya.\n\n"
            "INGATAN RELEVAN PENGGUNA (dipilih berdasarkan kecocokan dan dibatasi ukurannya):\n"
            f"{memories}\n\n"
            "Gunakan informasi tersebut untuk membantu percakapan. "
            "Jangan menganggap informasi yang tidak tersedia sebagai fakta."
        )

        self.messages.append({"role": "user", "content": user_input})
        try:
            response = generate_response(self.messages)
        except Exception:
            self.messages.pop()
            raise

        self.messages.append({"role": "assistant", "content": response})
        save_exchange(
            user_input,
            response,
            session_id=self.current_session["id"],
        )

        try:
            extraction = extract_memories(user_input)
            self.last_proposed_memories = extraction["new_memories"]
            self.last_proposed_updates = extraction["updates"]
            self.last_memory_warnings = extraction.get("warnings", [])
        except Exception as error:
            self.last_proposed_memories = []
            self.last_proposed_updates = []
            self.last_memory_error = f"{type(error).__name__}: {error}"
            self.last_memory_warnings = []

        return response
