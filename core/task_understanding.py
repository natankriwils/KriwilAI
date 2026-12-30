"""Lightweight task understanding used to give the planner structured context."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class TaskUnderstanding:
    goal: str
    task_type: str
    complexity: str
    likely_needs_tools: bool
    signals: tuple[str, ...]

    def to_dict(self):
        value = asdict(self)
        value["signals"] = list(self.signals)
        return value


def understand_task(goal: str) -> TaskUnderstanding:
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("Tujuan tugas tidak boleh kosong.")

    text = goal.strip()
    if len(text) > 4000:
        raise ValueError("Tujuan tugas terlalu panjang (maksimal 4000 karakter).")
    normalized = text.casefold()
    signals = []

    patterns = {
        "calculation": (r"\b(hitung|kalkulasi|berapa hasil|calculate|compute)\b",),
        "coding": (r"\b(kode|coding|program|debug|bug|python|java|javascript|fungsi|class)\b",),
        "writing": (r"\b(tulis|buatkan tulisan|draft|susun laporan|email|parafrase|ringkas)\b",),
        "research": (r"\b(riset|teliti|bandingkan|cari tahu|analisis sumber|research)\b",),
        "planning": (r"\b(rencana|rencanakan|langkah|tahapan|strategi|plan|susun)\b",),
    }

    scores = {}
    for task_type, regexes in patterns.items():
        matched = [pattern for pattern in regexes if re.search(pattern, normalized)]
        if matched:
            scores[task_type] = len(matched)
            signals.append(task_type)

    task_type = max(scores, key=scores.get) if scores else "general"
    words = re.findall(r"\w+", normalized)
    connectors = len(re.findall(r"\b(dan|lalu|kemudian|setelah|serta|beserta|and|then|after)\b", normalized))
    complexity = "multi_step" if len(words) >= 24 or connectors >= 2 or any(
        marker in normalized for marker in ("dari awal sampai", "secara menyeluruh", "end-to-end", "dari awal hingga")
    ) else "single_step"

    likely_needs_tools = task_type == "calculation" or any(
        term in normalized for term in ("gunakan tool", "jalankan", "eksekusi", "otomatis")
    )

    return TaskUnderstanding(
        goal=text,
        task_type=task_type,
        complexity=complexity,
        likely_needs_tools=likely_needs_tools,
        signals=tuple(signals),
    )
