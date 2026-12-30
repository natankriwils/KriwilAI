"""Workspace-scoped file and diagnostic tools for Kriwil AI.

No arbitrary shell command is exposed. Paths are confined to one configured
workspace, and sensitive directories/files are deliberately excluded.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from memory.storage import BASE_DIR
from tools.registry import ToolValidationError

_BLOCKED_DIRS = {
    ".git", ".venv", "venv", "env", "__pycache__", "node_modules",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".kriwil-backups", "database", "secrets", ".ssh", ".aws", ".azure", ".kube", ".gnupg",
    ".secrets", ".config", ".docker", "dist", "build",
}
_BLOCKED_NAMES = {
    ".env", ".netrc", ".git-credentials", ".npmrc", ".pypirc",
    "id_rsa", "id_ed25519", "credentials.json", "secrets.json",
}
_BLOCKED_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx"}
MAX_READ_BYTES = 512 * 1024
MAX_WRITE_CHARS = 40_000


def get_workspace_root(workspace_root=None) -> Path:
    configured = workspace_root or os.getenv("KRIWIL_WORKSPACE")
    root = Path(configured).expanduser() if configured else BASE_DIR
    root = root.resolve()
    if not root.exists() or not root.is_dir():
        raise ToolValidationError("Workspace tidak ditemukan atau bukan direktori.")
    return root


def _is_blocked_relative(relative: Path) -> bool:
    parts = relative.parts
    if any(part.casefold() in _BLOCKED_DIRS for part in parts):
        return True
    name = parts[-1] if parts else ""
    lowered = name.casefold()
    if lowered in _BLOCKED_NAMES or lowered.startswith(".env."):
        return True
    if Path(lowered).suffix in _BLOCKED_SUFFIXES:
        return True
    if lowered.endswith((".secret", ".secrets", ".token")):
        return True
    return False


def _resolve_workspace_path(relative_path, workspace_root=None, *, allow_root=False):
    if not isinstance(relative_path, str):
        raise ToolValidationError("Path harus berupa teks relatif terhadap workspace.")
    raw = relative_path.strip().replace("\\", "/")
    if "\x00" in raw:
        raise ToolValidationError("Path mengandung karakter yang tidak valid.")
    if len(raw) > 240:
        raise ToolValidationError("Path terlalu panjang (maksimal 240 karakter).")
    if not raw and allow_root:
        relative = Path()
    else:
        relative = Path(raw)
        if not raw or relative.is_absolute() or re.match(r"^[A-Za-z]:", raw):
            raise ToolValidationError("Gunakan path relatif di dalam workspace.")
        if any(part in ("..", "") for part in raw.split("/")):
            raise ToolValidationError("Path traversal tidak diizinkan.")
    if _is_blocked_relative(relative):
        raise ToolValidationError("Path tersebut termasuk lokasi/file yang dilindungi.")

    root = get_workspace_root(workspace_root)
    candidate = root / relative
    # Reject symlinks instead of following them, even when they currently point inward.
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ToolValidationError("Akses melalui symbolic link tidak diizinkan.")
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ToolValidationError("Path berada di luar workspace yang diizinkan.") from error
    return root, resolved, relative


def list_workspace_files(directory="", max_entries=100, workspace_root=None):
    if not isinstance(max_entries, int) or isinstance(max_entries, bool) or not 1 <= max_entries <= 200:
        raise ToolValidationError("max_entries harus berada pada rentang 1-200.")
    root, target, relative = _resolve_workspace_path(
        directory, workspace_root, allow_root=True
    )
    if not target.exists() or not target.is_dir():
        raise ToolValidationError("Direktori workspace tidak ditemukan.")

    items = []
    try:
        children = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.casefold()))
    except OSError as error:
        raise ToolValidationError(f"Direktori tidak dapat dibaca: {error}") from error

    for child in children:
        rel_child = child.relative_to(root)
        if child.is_symlink() or _is_blocked_relative(rel_child):
            continue
        try:
            is_dir = child.is_dir()
            size = None if is_dir else child.stat().st_size
        except OSError:
            continue
        items.append({
            "path": rel_child.as_posix(),
            "type": "directory" if is_dir else "file",
            "size_bytes": size,
        })
        if len(items) >= max_entries:
            break
    return {"workspace": "authorized_workspace", "directory": relative.as_posix() or ".", "items": items,
            "truncated": len(children) > len(items)}


def read_workspace_file(path, max_chars=12000, workspace_root=None):
    if not isinstance(max_chars, int) or isinstance(max_chars, bool) or not 1 <= max_chars <= 20000:
        raise ToolValidationError("max_chars harus berada pada rentang 1-20000.")
    root, target, relative = _resolve_workspace_path(path, workspace_root)
    if not target.exists() or not target.is_file():
        raise ToolValidationError("File tidak ditemukan.")
    try:
        if target.stat().st_size > MAX_READ_BYTES:
            raise ToolValidationError("File terlalu besar untuk dibaca (maksimal 512 KB).")
        with target.open("rb") as stream:
            data = stream.read(MAX_READ_BYTES + 1)
    except OSError as error:
        raise ToolValidationError(f"File tidak dapat dibaca: {error}") from error
    if len(data) > MAX_READ_BYTES:
        raise ToolValidationError("File terlalu besar untuk dibaca (maksimal 512 KB).")
    if b"\x00" in data:
        raise ToolValidationError("File tampak berupa file biner; hanya file teks yang didukung.")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ToolValidationError("File bukan teks UTF-8 yang didukung.") from error
    digest = hashlib.sha256(data).hexdigest()
    return {
        "path": relative.as_posix(),
        "content": content[:max_chars],
        "truncated": len(content) > max_chars,
        "size_bytes": len(data),
        "sha256": digest,
    }


def write_workspace_file(path, content, expected_sha256, workspace_root=None):
    if not isinstance(content, str) or not content:
        raise ToolValidationError("Konten file tidak boleh kosong.")
    if "\x00" in content:
        raise ToolValidationError("Konten tidak boleh mengandung null byte.")
    if len(content) > MAX_WRITE_CHARS:
        raise ToolValidationError(f"Konten terlalu panjang (maksimal {MAX_WRITE_CHARS} karakter).")
    if not isinstance(expected_sha256, str):
        raise ToolValidationError("expected_sha256 wajib berupa teks.")

    root, target, relative = _resolve_workspace_path(path, workspace_root)
    if not target.parent.exists() or not target.parent.is_dir():
        raise ToolValidationError("Direktori tujuan belum ada; buat direktori secara manual terlebih dahulu.")
    backup_path = None
    if target.exists():
        if not target.is_file():
            raise ToolValidationError("Tujuan bukan file biasa.")
        if target.stat().st_size > MAX_READ_BYTES:
            raise ToolValidationError("File terlalu besar untuk diperbarui melalui tool workspace.")
        current_bytes = target.read_bytes()
        current_hash = hashlib.sha256(current_bytes).hexdigest()
        if expected_sha256 != current_hash:
            raise ToolValidationError("File berubah sejak rencana dibuat. Baca ulang file dan buat rencana baru.")
        operation = "updated"
        # Preserve the previous file before an approved overwrite.
        import time
        backup_base = root / ".kriwil-backups"
        if backup_base.is_symlink():
            raise ToolValidationError("Folder backup workspace tidak boleh berupa symbolic link.")
        backup_root = backup_base / str(time.time_ns())
        backup_path = backup_root / relative
        try:
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.resolve(strict=False).relative_to(root)
            shutil.copy2(target, backup_path)
        except OSError as error:
            raise ToolValidationError(f"Backup otomatis gagal; file tidak diubah: {error}") from error
    else:
        if expected_sha256 != "NEW_FILE":
            raise ToolValidationError("File belum ada. Untuk membuat file baru, gunakan expected_sha256='NEW_FILE'.")
        operation = "created"

    encoded = content.encode("utf-8")
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=".kriwil-", suffix=".tmp", delete=False) as stream:
            temp_name = stream.name
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if operation == "updated":
            if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != expected_sha256:
                raise ToolValidationError("File berubah saat proses penulisan. Tidak ada perubahan yang diterapkan.")
        elif target.exists():
            raise ToolValidationError("File baru muncul saat proses penulisan. Buat rencana ulang sebelum menimpanya.")
        os.replace(temp_name, target)
    except ToolValidationError:
        if temp_name:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
        raise
    except OSError as error:
        if temp_name:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
        raise ToolValidationError(f"File gagal ditulis: {error}") from error

    return {
        "path": relative.as_posix(),
        "operation": operation,
        "bytes_written": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "backup_path": backup_path.relative_to(root).as_posix() if backup_path else None,
    }


def compile_workspace_python(paths, workspace_root=None):
    if not isinstance(paths, list) or not paths or len(paths) > 30:
        raise ToolValidationError("paths harus berupa daftar 1-30 file Python.")
    root = get_workspace_root(workspace_root)
    validated = []
    for path in paths:
        _, target, relative = _resolve_workspace_path(path, root)
        if target.suffix.casefold() != ".py" or not target.is_file():
            raise ToolValidationError(f"Bukan file Python yang tersedia: {path}")
        validated.append(relative.as_posix())
    command = [sys.executable, "-m", "py_compile", *validated]
    return _run_diagnostic(command, root, timeout=45)

def run_workspace_tests(test_dir="tests", pattern="test*.py", timeout_seconds=120, workspace_root=None):
    if pattern == "":
        pattern = "test*.py"

    if not isinstance(pattern, str) or not re.fullmatch(r"test[A-Za-z0-9_*.-]*\.py", pattern):
        raise ToolValidationError("Pola test harus diawali 'test' dan berakhiran '.py'.")
    if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or not 5 <= timeout_seconds <= 180:
        raise ToolValidationError("timeout_seconds harus berada pada rentang 5-180.")
    root, target, relative = _resolve_workspace_path(test_dir, workspace_root)
    if not target.exists() or not target.is_dir():
        raise ToolValidationError("Folder pengujian tidak ditemukan.")
    if not relative.parts or relative.parts[0].casefold() != "tests":
        raise ToolValidationError("Pengujian hanya boleh dijalankan dari folder tests.")
    command = [sys.executable, "-m", "unittest", "discover", "-s", relative.as_posix(), "-p", pattern, "-v"]
    return _run_diagnostic(command, root, timeout=timeout_seconds)

def get_workspace_git_status(workspace_root=None):
    root = get_workspace_root(workspace_root)
    git = shutil.which("git")
    if not git:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": "Git tidak ditemukan pada PATH."}
    return _run_diagnostic([git, "status", "--short", "--branch"], root, timeout=15)


def _run_diagnostic(command, cwd, timeout):
    try:
        completed = subprocess.run(
            command, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, shell=False,
            check=False,
        )
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-12000:],
            "stderr": completed.stderr[-12000:],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": f"Proses melewati batas waktu {timeout} detik."}
    except OSError as error:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": f"Proses gagal dijalankan: {type(error).__name__}: {error}"}


def build_workspace_context(goal, workspace_root=None, *, max_chars=18000):
    """Give the planner a small, safe project index and snapshots of named files."""
    root = get_workspace_root(workspace_root)
    all_files = []
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        relative_dir = current_path.relative_to(root)
        directories[:] = [
            name for name in sorted(directories)
            if name.casefold() not in _BLOCKED_DIRS
            and not (current_path / name).is_symlink()
        ]
        for filename in sorted(filenames):
            candidate = current_path / filename
            relative = candidate.relative_to(root)
            if candidate.is_symlink() or _is_blocked_relative(relative):
                continue
            try:
                size = candidate.stat().st_size
            except OSError:
                continue
            all_files.append({"path": relative.as_posix(), "size_bytes": size})
            if len(all_files) >= 160:
                break
        if len(all_files) >= 160:
            break

    goal_folded = goal.casefold()
    selected = [
        item["path"] for item in all_files
        if item["path"].casefold() in goal_folded
        or Path(item["path"]).name.casefold() in goal_folded
    ][:4]
    lines = ["Workspace root: direktori proyek yang telah diizinkan (path absolut tidak dikirim ke model).", "Indeks file yang aman dan tersedia:"]
    lines.extend(f"- {item['path']} ({item['size_bytes']} byte)" for item in all_files[:100])
    used = sum(len(line) + 1 for line in lines)
    if selected:
        lines.append("\nSnapshot file yang disebut langsung dalam tujuan (hanya konteks baca):")
        for path in selected:
            try:
                snapshot = read_workspace_file(path, max_chars=5000, workspace_root=root)
            except ToolValidationError:
                continue
            block = (
                f"\n--- FILE {snapshot['path']} | SHA256 {snapshot['sha256']} | "
                f"TRUNCATED {snapshot['truncated']} ---\n{snapshot['content']}\n--- END FILE ---"
            )
            if used + len(block) > max_chars:
                break
            lines.append(block)
            used += len(block)
    return "\n".join(lines)[:max_chars]
