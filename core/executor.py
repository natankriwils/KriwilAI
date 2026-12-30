"""Sequential plan execution with approval, dependency, and result evaluation."""
from __future__ import annotations

from tools.registry import ToolApprovalRequired, ToolRegistry, ToolError


class PlanExecutor:
    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def execute(self, plan: dict, *, approved=False):
        if not approved:
            raise ToolApprovalRequired("Eksekusi rencana membutuhkan persetujuan pengguna.")

        steps = plan.get("steps", [])
        status_by_id = {}
        for step in steps:
            dependencies = step.get("depends_on", [])
            if any(status_by_id.get(dep) != "completed" for dep in dependencies):
                step["status"] = "blocked"
                step["evaluation"] = "blocked_by_dependency"
                step["error"] = "Dependensi sebelumnya belum selesai."
                status_by_id[step["id"]] = step["status"]
                continue

            tool_name = step.get("tool")
            if tool_name is None:
                step["status"] = "manual_required"
                step["evaluation"] = "manual_action_required"
                step["result"] = "Langkah ini membutuhkan tindakan manual atau kemampuan yang belum tersedia."
                step["error"] = None
                status_by_id[step["id"]] = step["status"]
                continue

            try:
                # Plans are persisted; validate tool and arguments again at execution time.
                self.registry.validate_arguments(tool_name, step.get("arguments", {}))
                result = self.registry.execute(
                    tool_name,
                    step.get("arguments", {}),
                    approved=approved,
                )
                step["result"] = result
                if isinstance(result, dict) and result.get("ok") is False:
                    step["status"] = "failed"
                    step["evaluation"] = "tool_reported_failure"
                    step["error"] = result.get("stderr") or result.get("error") or "Tool melaporkan operasi gagal."
                else:
                    step["status"] = "completed"
                    step["evaluation"] = "successful_result"
                    step["error"] = None
            except ToolError as error:
                step["status"] = "failed"
                step["evaluation"] = "tool_error"
                step["error"] = str(error)
                step["result"] = None
            except Exception as error:  # Defensive boundary for unexpected handler failures.
                step["status"] = "failed"
                step["evaluation"] = "unexpected_error"
                step["error"] = f"{type(error).__name__}: {error}"
                step["result"] = None
            status_by_id[step["id"]] = step["status"]

        statuses = [step.get("status") for step in steps]
        completed = statuses.count("completed")
        failed = statuses.count("failed")
        manual = statuses.count("manual_required")
        blocked = statuses.count("blocked")
        if statuses and completed == len(statuses):
            final_status = "completed"
        elif completed:
            final_status = "partially_completed"
        elif failed:
            final_status = "failed"
        elif manual or blocked:
            final_status = "manual_required"
        else:
            final_status = "failed"

        summary = {
            "total": len(statuses),
            "completed": completed,
            "failed": failed,
            "manual_required": manual,
            "blocked": blocked,
        }
        return {
            "status": final_status,
            "steps": steps,
            "summary": summary,
            "recovery_note": (
                "Langkah yang bergantung pada langkah gagal/manual diblokir; langkah independen tetap dievaluasi."
                if failed or manual else None
            ),
        }
