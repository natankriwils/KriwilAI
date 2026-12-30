"""Deterministic built-in tools with explicit capability boundaries."""
from __future__ import annotations

import ast
import math
import operator
from datetime import datetime

from tools.registry import ToolDefinition, ToolRegistry, ToolValidationError
from tools.workspace import (
    build_workspace_context,
    compile_workspace_python,
    get_workspace_git_status,
    list_workspace_files,
    read_workspace_file,
    run_workspace_tests,
    write_workspace_file,
)


_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPERATORS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def safe_calculate(expression: str):
    if not isinstance(expression, str) or not expression.strip():
        raise ToolValidationError("Ekspresi perhitungan tidak boleh kosong.")
    if len(expression) > 200:
        raise ToolValidationError("Ekspresi terlalu panjang (maksimal 200 karakter).")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as error:
        raise ToolValidationError("Format ekspresi matematika tidak valid.") from error

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            value = node.value
        elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 12:
                raise ToolValidationError("Pangkat terlalu besar.")
            value = _BINARY_OPERATORS[type(node.op)](left, right)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
            value = _UNARY_OPERATORS[type(node.op)](evaluate(node.operand))
        else:
            raise ToolValidationError("Ekspresi hanya mendukung angka dan operasi aritmetika dasar.")
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)) or abs(value) > 1e100:
            raise ToolValidationError("Hasil perhitungan berada di luar batas aman.")
        return value

    try:
        result = evaluate(tree)
    except ZeroDivisionError as error:
        raise ToolValidationError("Tidak dapat membagi dengan nol.") from error
    except (OverflowError, ValueError) as error:
        raise ToolValidationError("Ekspresi tidak dapat dihitung dalam batas aman.") from error
    return {"expression": expression.strip(), "result": result}


def get_current_time():
    now = datetime.now().astimezone()
    return {"local_datetime": now.isoformat(timespec="seconds"), "timezone": now.tzname() or "local"}


def build_default_registry(workspace_root=None):
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="calculator",
        description="Menghitung ekspresi aritmetika dasar tanpa mengeksekusi kode.",
        parameters={"type": "object", "properties": {"expression": {"type": "string", "maxLength": 200}}, "required": ["expression"], "additionalProperties": False},
        handler=safe_calculate, requires_approval=False, category="utility",
    ))
    registry.register(ToolDefinition(
        name="current_time",
        description="Mengambil tanggal dan waktu lokal komputer saat ini.",
        parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        handler=get_current_time, requires_approval=False, category="utility",
    ))

    def bind(function):
        return lambda **kwargs: function(**kwargs, workspace_root=workspace_root)

    registry.register(ToolDefinition(
        name="workspace_list_files",
        description="Melihat daftar file/folder dalam workspace yang diizinkan; lokasi sensitif otomatis disembunyikan.",
        parameters={"type": "object", "properties": {
            "directory": {"type": "string", "maxLength": 240},
            "max_entries": {"type": "integer", "minimum": 1, "maximum": 200},
        }, "required": [], "additionalProperties": False},
        handler=bind(list_workspace_files), requires_approval=False, category="workspace_read",
    ))
    registry.register(ToolDefinition(
        name="workspace_read_file",
        description="Membaca file teks UTF-8 di workspace; file rahasia, database, dan folder terlindungi ditolak.",
        parameters={"type": "object", "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 240},
            "max_chars": {"type": "integer", "minimum": 1, "maximum": 20000},
        }, "required": ["path"], "additionalProperties": False},
        handler=bind(read_workspace_file), requires_approval=False, category="workspace_read",
    ))
    registry.register(ToolDefinition(
        name="workspace_write_file",
        description="Membuat atau memperbarui file teks di workspace. Wajib menyertakan SHA-256 saat ini atau NEW_FILE; memerlukan persetujuan.",
        parameters={"type": "object", "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 240},
            "content": {"type": "string", "minLength": 1, "maxLength": 40000},
            "expected_sha256": {"type": "string", "minLength": 1, "maxLength": 64},
        }, "required": ["path", "content", "expected_sha256"], "additionalProperties": False},
        handler=bind(write_workspace_file), requires_approval=True, category="workspace_write",
    ))
    registry.register(ToolDefinition(
        name="workspace_compile_python",
        description="Memeriksa sintaks maksimal 30 file Python dengan py_compile tanpa mengimpor atau menjalankan aplikasinya.",
        parameters={"type": "object", "properties": {
            "paths": {"type": "array", "minItems": 1, "maxItems": 30, "items": {"type": "string"}},
        }, "required": ["paths"], "additionalProperties": False},
        handler=bind(compile_workspace_python), requires_approval=True, category="workspace_diagnostics",
    ))
    registry.register(ToolDefinition(
        name="workspace_run_tests",
        description="Menjalankan unittest dari dalam folder tests workspace; kode test akan dieksekusi dan memerlukan persetujuan.",
        parameters={"type": "object", "properties": {
            "test_dir": {"type": "string", "maxLength": 120},
            "pattern": {"type": "string", "maxLength": 80},
            "timeout_seconds": {"type": "integer", "minimum": 5, "maximum": 180},
        }, "required": [], "additionalProperties": False},
        handler=bind(run_workspace_tests), requires_approval=True, category="workspace_diagnostics",
    ))
    registry.register(ToolDefinition(
        name="workspace_git_status",
        description="Menampilkan git status read-only untuk workspace; tidak mengubah repository.",
        parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        handler=lambda: get_workspace_git_status(workspace_root=workspace_root), requires_approval=False, category="workspace_read",
    ))
    return registry
