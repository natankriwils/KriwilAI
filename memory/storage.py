import sqlite3
from contextlib import contextmanager
from pathlib import Path

from memory.dedup import is_near_duplicate, is_valid_update

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "kriwil.db"


@contextmanager
def get_connection():
    """Yield a configured SQLite connection and always close it afterwards."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _columns(connection, table):
    return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}


def _ensure_memory_child_foreign_keys(db):
    """Rebuild legacy child tables once so deleting a memory cascades safely."""
    definitions = {
        "pending_memory_updates": """CREATE TABLE {table} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
            category TEXT NOT NULL, content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        "memory_versions": """CREATE TABLE {table} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
            old_category TEXT NOT NULL, old_content TEXT NOT NULL,
            new_category TEXT NOT NULL, new_content TEXT NOT NULL,
            changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
    }
    for table, create_sql in definitions.items():
        fk_rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        has_cascade = any(row["table"] == "memories" and row["from"] == "memory_id" and row["on_delete"].upper() == "CASCADE" for row in fk_rows)
        if has_cascade:
            continue
        temp = table + "_v022_new"
        db.execute(f"DROP TABLE IF EXISTS {temp}")
        db.execute(create_sql.format(table=temp))
        columns = ("id,memory_id,category,content,created_at" if table == "pending_memory_updates"
                   else "id,memory_id,old_category,old_content,new_category,new_content,changed_at")
        db.execute(f"INSERT INTO {temp} ({columns}) SELECT {columns} FROM {table} WHERE memory_id IN (SELECT id FROM memories)")
        db.execute(f"DROP TABLE {table}")
        db.execute(f"ALTER TABLE {temp} RENAME TO {table}")


def init_db():
    with get_connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT 'Percakapan Baru',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL,
            content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
            content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS pending_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
            content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS pending_memory_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id INTEGER NOT NULL,
            category TEXT NOT NULL, content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS memory_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id INTEGER NOT NULL,
            old_category TEXT NOT NULL, old_content TEXT NOT NULL,
            new_category TEXT NOT NULL, new_content TEXT NOT NULL,
            changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

        if "session_id" not in _columns(db, "messages"):
            db.execute("ALTER TABLE messages ADD COLUMN session_id INTEGER REFERENCES sessions(id)")
        legacy = db.execute("SELECT COUNT(*) AS n, MIN(created_at) AS first_at, MAX(created_at) AS last_at FROM messages WHERE session_id IS NULL").fetchone()
        if legacy["n"]:
            cursor = db.execute("INSERT INTO sessions(title, created_at, updated_at) VALUES (?, ?, ?)",
                                ("Percakapan Sebelumnya", legacy["first_at"], legacy["last_at"]))
            db.execute("UPDATE messages SET session_id=? WHERE session_id IS NULL", (cursor.lastrowid,))

        # Additive migrations: existing memory IDs/content/history are preserved.
        memory_columns = _columns(db, "memories")
        additions = {
            "importance": "INTEGER NOT NULL DEFAULT 3",
            "status": "TEXT NOT NULL DEFAULT 'active'",
            "source_session_id": "INTEGER",
            "updated_at": "TIMESTAMP",
            "last_accessed_at": "TIMESTAMP",
        }
        for name, definition in additions.items():
            if name not in memory_columns:
                db.execute(f"ALTER TABLE memories ADD COLUMN {name} {definition}")
        db.execute("UPDATE memories SET updated_at=COALESCE(updated_at, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_memories_status_category ON memories(status, category)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id)")
        _ensure_memory_child_foreign_keys(db)
        db.execute("CREATE INDEX IF NOT EXISTS idx_pending_updates_memory ON pending_memory_updates(memory_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS agent_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
            goal TEXT NOT NULL,
            summary TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_approval',
            plan_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_agent_plans_session_status ON agent_plans(session_id,status,id)")


def _dict(row, keys):
    return {key: row[key] for key in keys}


def create_session(title="Percakapan Baru"):
    with get_connection() as db:
        cur = db.execute("INSERT INTO sessions(title) VALUES (?)", (title,))
        return cur.lastrowid


def get_latest_session():
    with get_connection() as db:
        row = db.execute("SELECT id,title,created_at,updated_at FROM sessions ORDER BY updated_at DESC,id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def get_or_create_session():
    return get_latest_session() or get_session(create_session())


def list_sessions():
    with get_connection() as db:
        return [dict(r) for r in db.execute("SELECT id,title,created_at,updated_at FROM sessions ORDER BY updated_at DESC,id DESC")]


def get_session(session_id):
    with get_connection() as db:
        row = db.execute("SELECT id,title,created_at,updated_at FROM sessions WHERE id=?", (session_id,)).fetchone()
    return dict(row) if row else None


def update_session_title(session_id, title):
    with get_connection() as db:
        cur = db.execute("UPDATE sessions SET title=? WHERE id=?", (title, session_id))
        return cur.rowcount > 0


def save_message(role, content, session_id=None):
    session_id = session_id or get_or_create_session()["id"]
    with get_connection() as db:
        db.execute("INSERT INTO messages(role,content,session_id) VALUES(?,?,?)", (role, content, session_id))
        db.execute("UPDATE sessions SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,))


def save_exchange(user_input, assistant_response, session_id=None):
    session_id = session_id or get_or_create_session()["id"]
    with get_connection() as db:
        db.executemany("INSERT INTO messages(role,content,session_id) VALUES(?,?,?)",
                       [("user", user_input, session_id), ("assistant", assistant_response, session_id)])
        db.execute("UPDATE sessions SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,))


def load_messages(limit=20, session_id=None):
    with get_connection() as db:
        if session_id is None:
            rows = db.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = db.execute("SELECT role,content FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?", (session_id, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def _memory_rows(query, params=()):
    with get_connection() as db:
        return [dict(r) for r in db.execute(query, params)]


def load_memories(category=None, include_archived=False):
    where, params = [], []
    if not include_archived:
        where.append("status='active'")
    if category:
        where.append("category=?"); params.append(category)
    clause = " WHERE " + " AND ".join(where) if where else ""
    return _memory_rows("SELECT id,category,content,created_at,importance,status,source_session_id,updated_at,last_accessed_at FROM memories" + clause + " ORDER BY id DESC", params)


def save_memory(category, content, importance=3, source_session_id=None):
    """Direct save retained for compatibility; new extracted memories should use proposals."""
    with get_connection() as db:
        cur = db.execute("INSERT INTO memories(category,content,importance,source_session_id,updated_at) VALUES(?,?,?,?,CURRENT_TIMESTAMP)",
                         (category, content.strip(), max(1, min(5, int(importance))), source_session_id))
        return cur.lastrowid


def propose_memory(category, content, importance=3):
    if not isinstance(category, str) or not isinstance(content, str):
        return False
    content = content.strip()
    if not content or len(content) > 1000:
        return False
    with get_connection() as db:
        memories = db.execute("SELECT content FROM memories").fetchall()
        pending = db.execute("SELECT content FROM pending_memories").fetchall()
        if any(is_near_duplicate(content, row["content"]) for row in [*memories, *pending]):
            return False
        db.execute("INSERT INTO pending_memories(category,content) VALUES(?,?)", (category, content))
    return True


def load_pending_memories():
    return _memory_rows("SELECT id,category,content,created_at FROM pending_memories ORDER BY id ASC")


def _similarity_words(a, b):
    """Backward-compatible alias for the shared conservative similarity check."""
    from memory.dedup import similarity
    return similarity(a, b)


def approve_memory(memory_id):
    with get_connection() as db:
        row = db.execute("SELECT category,content FROM pending_memories WHERE id=?", (memory_id,)).fetchone()
        if not row: return False
        duplicate = db.execute("SELECT id,content FROM memories").fetchall()
        if any(is_near_duplicate(r["content"], row["content"]) for r in duplicate):
            db.execute("DELETE FROM pending_memories WHERE id=?", (memory_id,))
            return "duplicate"
        db.execute("INSERT INTO memories(category,content,updated_at) VALUES(?,?,CURRENT_TIMESTAMP)", (row["category"], row["content"]))
        db.execute("DELETE FROM pending_memories WHERE id=?", (memory_id,))
    return True


def reject_memory(memory_id):
    with get_connection() as db:
        return db.execute("DELETE FROM pending_memories WHERE id=?", (memory_id,)).rowcount > 0


def search_memories(keyword, include_archived=False):
    status = "" if include_archived else " AND status='active'"
    return _memory_rows("SELECT id,category,content,created_at,importance,status FROM memories WHERE (content LIKE ? OR category LIKE ?)" + status + " ORDER BY id DESC", (f"%{keyword}%", f"%{keyword}%"))


def delete_memory(memory_id):
    """Delete a memory; child update/version rows are removed by FK cascade."""
    with get_connection() as db:
        return db.execute("DELETE FROM memories WHERE id=?", (memory_id,)).rowcount > 0


def archive_memory(memory_id):
    with get_connection() as db:
        return db.execute("UPDATE memories SET status='archived',updated_at=CURRENT_TIMESTAMP WHERE id=? AND status='active'", (memory_id,)).rowcount > 0


def restore_memory(memory_id):
    with get_connection() as db:
        return db.execute("UPDATE memories SET status='active',updated_at=CURRENT_TIMESTAMP WHERE id=? AND status='archived'", (memory_id,)).rowcount > 0


def get_memory(memory_id):
    with get_connection() as db:
        row = db.execute("SELECT id,category,content,created_at,importance,status,source_session_id,updated_at,last_accessed_at FROM memories WHERE id=?", (memory_id,)).fetchone()
        if row:
            db.execute("UPDATE memories SET last_accessed_at=CURRENT_TIMESTAMP WHERE id=?", (memory_id,))
    return dict(row) if row else None


def memory_stats():
    with get_connection() as db:
        counts = {r["status"]: r["n"] for r in db.execute("SELECT status,COUNT(*) n FROM memories GROUP BY status")}
        pending = db.execute("SELECT COUNT(*) FROM pending_memories").fetchone()[0]
        updates = db.execute("SELECT COUNT(*) FROM pending_memory_updates").fetchone()[0]
        versions = db.execute("SELECT COUNT(*) FROM memory_versions").fetchone()[0]
    return {"active": counts.get("active", 0), "archived": counts.get("archived", 0), "pending": pending, "pending_updates": updates, "versions": versions}


def get_memory_versions(memory_id):
    return _memory_rows("SELECT id,memory_id,old_category,old_content,new_category,new_content,changed_at FROM memory_versions WHERE memory_id=? ORDER BY id DESC", (memory_id,))


def propose_memory_update(memory_id, category, content):
    if not isinstance(content, str) or not isinstance(category, str):
        return False
    content = content.strip()
    if not content or len(content) > 1000:
        return False
    with get_connection() as db:
        memory = db.execute("SELECT category,status,content FROM memories WHERE id=?", (memory_id,)).fetchone()
        if not memory or memory["status"] != "active":
            return False
        if not is_valid_update(memory["category"], memory["content"], category, content):
            return False
        if db.execute("SELECT 1 FROM pending_memory_updates WHERE memory_id=?", (memory_id,)).fetchone():
            return False
        others = db.execute("SELECT content FROM memories WHERE id<>?", (memory_id,)).fetchall()
        if any(is_near_duplicate(content, row["content"]) for row in others):
            return False
        db.execute("INSERT INTO pending_memory_updates(memory_id,category,content) VALUES(?,?,?)", (memory_id, category, content))
    return True


def load_pending_updates():
    return _memory_rows("""SELECT u.id,u.memory_id,u.category,u.content,u.created_at,
        m.category old_category,m.content old_content FROM pending_memory_updates u
        LEFT JOIN memories m ON u.memory_id=m.id ORDER BY u.id ASC""")


def approve_memory_update(update_id):
    with get_connection() as db:
        row = db.execute("SELECT memory_id,category,content FROM pending_memory_updates WHERE id=?", (update_id,)).fetchone()
        if not row: return False
        old = db.execute("SELECT category,content,status FROM memories WHERE id=?", (row["memory_id"],)).fetchone()
        if not old or old["status"] != "active" or old["category"] != row["category"]:
            db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,)); return False
        if old["content"].strip().casefold() == row["content"].strip().casefold():
            db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,)); return "unchanged"
        if not is_valid_update(old["category"], old["content"], row["category"], row["content"]):
            db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,)); return "invalid"
        other = db.execute("SELECT content FROM memories WHERE id<>?", (row["memory_id"],)).fetchall()
        if any(is_near_duplicate(r["content"], row["content"]) for r in other):
            db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,)); return "duplicate"
        db.execute("INSERT INTO memory_versions(memory_id,old_category,old_content,new_category,new_content) VALUES(?,?,?,?,?)",
                   (row["memory_id"], old["category"], old["content"], row["category"], row["content"]))
        db.execute("UPDATE memories SET category=?,content=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (row["category"], row["content"], row["memory_id"]))
        db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,))
    return True


def reject_memory_update(update_id):
    with get_connection() as db:
        return db.execute("DELETE FROM pending_memory_updates WHERE id=?", (update_id,)).rowcount > 0
