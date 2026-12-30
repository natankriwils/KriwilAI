"""Persistence for agent plans; shares the application's SQLite connection policy."""
from __future__ import annotations

import json

from memory.storage import get_connection


def save_agent_plan(session_id, goal, plan, status="pending_approval"):
    plan_json = json.dumps(plan, ensure_ascii=False)
    with get_connection() as db:
        cursor = db.execute(
            "INSERT INTO agent_plans(session_id,goal,summary,status,plan_json) VALUES(?,?,?,?,?)",
            (session_id, goal, plan.get("summary", ""), status, plan_json),
        )
        return cursor.lastrowid


def get_agent_plan(plan_id):
    with get_connection() as db:
        row = db.execute(
            "SELECT id,session_id,goal,summary,status,plan_json,created_at,updated_at "
            "FROM agent_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
    if not row:
        return None
    result = dict(row)
    try:
        result["plan"] = json.loads(result.pop("plan_json"))
    except (TypeError, json.JSONDecodeError):
        result["plan"] = {"summary": result["summary"], "steps": []}
    return result


def list_agent_plans(session_id=None, limit=20):
    with get_connection() as db:
        if session_id is None:
            rows = db.execute(
                "SELECT id,session_id,goal,summary,status,created_at,updated_at "
                "FROM agent_plans ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id,session_id,goal,summary,status,created_at,updated_at "
                "FROM agent_plans WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
    return [dict(row) for row in rows]


def update_agent_plan(plan_id, plan, status, expected_status=None):
    plan_json = json.dumps(plan, ensure_ascii=False)
    with get_connection() as db:
        if expected_status is None:
            cursor = db.execute(
                "UPDATE agent_plans SET plan_json=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (plan_json, status, plan_id),
            )
        elif isinstance(expected_status, (tuple, list, set)):
            statuses = tuple(expected_status)
            if not statuses:
                return False
            placeholders = ",".join("?" for _ in statuses)
            cursor = db.execute(
                f"UPDATE agent_plans SET plan_json=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND status IN ({placeholders})",
                (plan_json, status, plan_id, *statuses),
            )
        else:
            cursor = db.execute(
                "UPDATE agent_plans SET plan_json=?,status=?,updated_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND status=?",
                (plan_json, status, plan_id, expected_status),
            )
        return cursor.rowcount > 0
