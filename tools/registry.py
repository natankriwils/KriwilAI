"""Allowlisted tool registry with argument validation and approval enforcement."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Callable


class ToolError(Exception):
    """Base exception for tool registry and execution errors."""


class ToolNotFoundError(ToolError):
    pass


class ToolValidationError(ToolError):
    pass


class ToolApprovalRequired(ToolError):
    pass


class ToolExecutionError(ToolError):
    pass


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., Any]
    requires_approval: bool = True
    category: str = "general"
    enabled: bool = True

    def public_description(self):
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "requires_approval": self.requires_approval,
            "category": self.category,
            "enabled": self.enabled,
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition):
        if not isinstance(tool, ToolDefinition):
            raise TypeError("Tool harus berupa ToolDefinition.")
        if not tool.name or not tool.name.replace("_", "").isalnum():
            raise ValueError("Nama tool hanya boleh berisi huruf, angka, dan underscore.")
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' sudah terdaftar.")
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str):
        tool = self._tools.get(name)
        if tool is None or not tool.enabled:
            raise ToolNotFoundError(f"Tool '{name}' tidak tersedia.")
        return tool

    def list_tools(self, include_disabled=False):
        return [
            item.public_description()
            for item in self._tools.values()
            if include_disabled or item.enabled
        ]

    def validate_arguments(self, name: str, arguments: dict):
        tool = self.get(name)
        if not isinstance(arguments, dict):
            raise ToolValidationError("Argumen tool harus berupa objek.")

        schema = tool.parameters or {"type": "object", "properties": {}, "required": []}
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        allow_extra = schema.get("additionalProperties", False)

        missing = [key for key in required if key not in arguments]
        if missing:
            raise ToolValidationError("Argumen wajib belum tersedia: " + ", ".join(missing))

        extras = set(arguments) - set(properties)
        if extras and not allow_extra:
            raise ToolValidationError("Argumen tidak dikenal: " + ", ".join(sorted(extras)))

        for key, value in arguments.items():
            spec = properties.get(key, {})
            expected = spec.get("type")
            valid = True
            if expected == "string":
                valid = isinstance(value, str)
                if valid and "maxLength" in spec:
                    valid = len(value) <= spec["maxLength"]
                if valid and "minLength" in spec:
                    valid = len(value) >= spec["minLength"]
                if valid and "enum" in spec:
                    valid = value in spec["enum"]
            elif expected == "integer":
                valid = isinstance(value, int) and not isinstance(value, bool)
                if valid and "minimum" in spec:
                    valid = value >= spec["minimum"]
                if valid and "maximum" in spec:
                    valid = value <= spec["maximum"]
            elif expected == "number":
                valid = isinstance(value, (int, float)) and not isinstance(value, bool)
                if valid:
                    valid = math.isfinite(float(value))
                    if "minimum" in spec:
                        valid = valid and value >= spec["minimum"]
                    if "maximum" in spec:
                        valid = valid and value <= spec["maximum"]
            elif expected == "boolean":
                valid = isinstance(value, bool)
            elif expected == "object":
                valid = isinstance(value, dict)
            elif expected == "array":
                valid = isinstance(value, list)
                if valid and "minItems" in spec:
                    valid = len(value) >= spec["minItems"]
                if valid and "maxItems" in spec:
                    valid = len(value) <= spec["maxItems"]
                item_spec = spec.get("items", {})
                item_type = item_spec.get("type")
                if valid and item_type == "string":
                    valid = all(isinstance(item, str) for item in value)
            if not valid:
                raise ToolValidationError(f"Argumen '{key}' tidak sesuai dengan skema tipe/batas yang diharapkan ({expected}).")

        return arguments

    def execute(self, name: str, arguments: dict | None = None, *, approved=False):
        tool = self.get(name)
        if tool.requires_approval and not approved:
            raise ToolApprovalRequired(f"Tool '{name}' membutuhkan persetujuan pengguna.")
        validated = self.validate_arguments(name, {} if arguments is None else arguments)
        try:
            result = tool.handler(**validated)
            try:
                serialized = json.dumps(result, ensure_ascii=False, allow_nan=False)
                if len(serialized) > 500_000:
                    raise ToolExecutionError(
                        f"Tool '{name}' menghasilkan data melebihi batas 500 KB."
                    )
            except ToolExecutionError:
                raise
            except (TypeError, ValueError) as error:
                raise ToolExecutionError(
                    f"Tool '{name}' menghasilkan data yang tidak dapat disimpan."
                ) from error
            return result
        except ToolError:
            raise
        except Exception as error:
            raise ToolExecutionError(f"Tool '{name}' gagal: {type(error).__name__}: {error}") from error
