import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "kriwil.db"

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    return sqlite3.connect(DB_PATH)

def init_db():
    with get_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS pending_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS pending_memory_updates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS memory_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id INTEGER NOT NULL,
                old_category TEXT NOT NULL,
                old_content TEXT NOT NULL,
                new_category TEXT NOT NULL,
                new_content TEXT NOT NULL,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

def propose_memory_update(memory_id, category, content):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO pending_memory_updates
            (memory_id, category, content)
            VALUES (?, ?, ?)
            """,
            (memory_id, category, content)
        )

def load_pending_updates():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                updates.id,
                updates.memory_id,
                updates.category,
                updates.content,
                memories.category,
                memories.content
            FROM pending_memory_updates AS updates
            LEFT JOIN memories
                ON updates.memory_id = memories.id
            ORDER BY updates.id ASC
            """
        ).fetchall()

    return [
        {
            "id": row[0],
            "memory_id": row[1],
            "category": row[2],
            "content": row[3],
            "old_category": row[4],
            "old_content": row[5]
        }
        for row in rows
    ]

def approve_memory_update(update_id):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT memory_id, category, content
            FROM pending_memory_updates
            WHERE id = ?
            """,
            (update_id,)
        ).fetchone()

        if row is None:
            return False

        memory_id, new_category, new_content = row

        old_memory = connection.execute(
            """
            SELECT category, content
            FROM memories
            WHERE id = ?
            """,
            (memory_id,)
        ).fetchone()

        if old_memory is None:
            return False

        old_category, old_content = old_memory

        connection.execute(
            """
            INSERT INTO memory_versions (
                memory_id,
                old_category,
                old_content,
                new_category,
                new_content
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                memory_id,
                old_category,
                old_content,
                new_category,
                new_content
            )
        )

        connection.execute(
            """
            UPDATE memories
            SET category = ?, content = ?
            WHERE id = ?
            """,
            (new_category, new_content, memory_id)
        )

        connection.execute(
            """
            DELETE FROM pending_memory_updates
            WHERE id = ?
            """,
            (update_id,)
        )

    return True

def reject_memory_update(update_id):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            DELETE FROM pending_memory_updates
            WHERE id = ?
            """,
            (update_id,)
        )

    return cursor.rowcount > 0

def save_message(role, content):
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            (role, content)
        )

def save_exchange(user_input, assistant_response):
    with get_connection() as connection:
        connection.executemany(
            """
            INSERT INTO messages (role, content)
            VALUES (?, ?)
            """,
            [
                ("user", user_input),
                ("assistant", assistant_response)
            ]
        )

def load_messages(limit=20):
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT role, content
            FROM messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

    rows.reverse()

    return [
        {"role": role, "content": content}
        for role, content in rows
    ]

def save_memory(category, content):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO memories (category, content)
            VALUES (?, ?)
            """,
            (category, content)
        )

def load_memories(category=None):
    with get_connection() as connection:
        if category:
            rows = connection.execute(
                """
                SELECT id, category, content
                FROM memories
                WHERE category = ?
                ORDER BY id DESC
                """,
                (category,)
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, category, content
                FROM memories
                ORDER BY id DESC
                """
            ).fetchall()

    return [
        {
            "id": row[0],
            "category": row[1],
            "content": row[2]
        }
        for row in rows
    ]

def propose_memory(category, content):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO pending_memories (category, content)
            VALUES (?, ?)
            """,
            (category, content)
        )

def load_pending_memories():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, category, content
            FROM pending_memories
            ORDER BY id ASC
            """
        ).fetchall()

    return [
        {
            "id": row[0],
            "category": row[1],
            "content": row[2]
        }
        for row in rows
    ]

def approve_memory(memory_id):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT category, content
            FROM pending_memories
            WHERE id = ?
            """,
            (memory_id,)
        ).fetchone()

        if row is None:
            return False

        connection.execute(
            """
            INSERT INTO memories (category, content)
            VALUES (?, ?)
            """,
            row
        )

        connection.execute(
            "DELETE FROM pending_memories WHERE id = ?",
            (memory_id,)
        )

    return True

def reject_memory(memory_id):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM pending_memories WHERE id = ?",
            (memory_id,)
        )

    return cursor.rowcount > 0

def search_memories(keyword):
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, category, content
            FROM memories
            WHERE content LIKE ?
            OR category LIKE ?
            ORDER BY id DESC
            """,
            (f"%{keyword}%", f"%{keyword}%")
        ).fetchall()

    return [
        {
            "id": row[0],
            "category": row[1],
            "content": row[2]
        }
        for row in rows
    ]

def delete_memory(memory_id):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM memories WHERE id = ?",
            (memory_id,)
        )

    return cursor.rowcount > 0
