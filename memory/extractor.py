import json
import re

from providers.model_router import generate_response
from memory.dedup import get_keywords, is_near_duplicate, is_valid_update
from memory.storage import (
    propose_memory, propose_memory_update, load_memories,
    load_pending_memories, load_pending_updates,
)

ALLOWED_CATEGORIES = {"profile", "preferences", "project", "goals"}


def calculate_similarity(text_a, text_b):
    from memory.dedup import similarity
    return similarity(text_a, text_b)


def is_duplicate_memory(content, existing_memories):
    return any(is_near_duplicate(content, item.get("content", "")) for item in existing_memories)


def is_valid_memory_update(old_memory, new_category, new_content):
    return is_valid_update(old_memory.get("category"), old_memory.get("content", ""), new_category, new_content)


def _empty_result(warnings=None):
    return {"new_memories": [], "updates": [], "warnings": warnings or []}


def _parse_response(response):
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Respons ekstraksi memori kosong.")
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        result = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("Respons ekstraksi memori bukan JSON yang valid.") from error
    if not isinstance(result, dict):
        raise ValueError("Format hasil ekstraksi memori harus berupa objek JSON.")
    if not isinstance(result.get("new_memories"), list) or not isinstance(result.get("updates"), list):
        raise ValueError("Objek JSON harus memiliki new_memories dan updates berupa daftar.")
    return result


def extract_memories(user_input):
    if not isinstance(user_input, str) or not user_input.strip():
        return _empty_result()

    saved = load_memories()
    pending = load_pending_memories()
    pending_updates = load_pending_updates()
    messages = [
        {"role": "system", "content": """You are Kriwil AI's memory extraction system. Analyze only the latest user message. Propose durable, useful facts, preferences, project details, or goals; ignore questions, temporary states, casual remarks, and uncertain assumptions. Never infer sensitive personal data. Categories: profile, preferences, project, goals. Reuse/update an existing memory only when it is clearly the same subject. Never change category or invent IDs. Do not duplicate saved or pending items. Preserve facts and do not add unsupported details. Return JSON only in this shape: {\"new_memories\":[{\"category\":\"project\",\"content\":\"...\"}],\"updates\":[{\"memory_id\":1,\"category\":\"project\",\"content\":\"...\"}]}. Use empty arrays when nothing qualifies."""},
        {"role": "user", "content": "LATEST USER MESSAGE:\n" + user_input + "\n\nSAVED MEMORIES:\n" + json.dumps(saved, ensure_ascii=False) + "\n\nPENDING MEMORIES:\n" + json.dumps(pending, ensure_ascii=False) + "\n\nPENDING UPDATES:\n" + json.dumps(pending_updates, ensure_ascii=False)},
    ]
    result = _parse_response(generate_response(messages, task="structured"))
    warnings = []
    existing = saved + pending
    proposed_new = []

    for index, item in enumerate(result["new_memories"], start=1):
        if not isinstance(item, dict):
            warnings.append(f"Usulan baru #{index} diabaikan: format item bukan objek.")
            continue
        category, content = item.get("category"), item.get("content")
        if category not in ALLOWED_CATEGORIES or not isinstance(content, str):
            warnings.append(f"Usulan baru #{index} diabaikan: kategori atau isi tidak valid.")
            continue
        content = content.strip()
        if not content or len(content) > 1000:
            warnings.append(f"Usulan baru #{index} diabaikan: isi kosong atau terlalu panjang.")
            continue
        if is_duplicate_memory(content, existing):
            warnings.append(f"Usulan baru #{index} diabaikan: terdeteksi mirip dengan memori yang sudah ada.")
            continue
        if propose_memory(category, content):
            proposed = {"category": category, "content": content}
            proposed_new.append(proposed)
            existing.append(proposed)
        else:
            warnings.append(f"Usulan baru #{index} tidak tersimpan karena duplikasi atau validasi database.")

    saved_by_id = {memory["id"]: memory for memory in saved}
    pending_ids = {item["memory_id"] for item in pending_updates}
    proposed_updates = []
    for index, item in enumerate(result["updates"], start=1):
        if not isinstance(item, dict):
            warnings.append(f"Usulan pembaruan #{index} diabaikan: format item bukan objek.")
            continue
        memory_id, category, content = item.get("memory_id"), item.get("category"), item.get("content")
        if isinstance(memory_id, bool) or not isinstance(memory_id, int) or category not in ALLOWED_CATEGORIES or not isinstance(content, str):
            warnings.append(f"Usulan pembaruan #{index} diabaikan: ID, kategori, atau isi tidak valid.")
            continue
        old = saved_by_id.get(memory_id)
        content = content.strip()
        if not old or old.get("status") != "active" or memory_id in pending_ids:
            warnings.append(f"Usulan pembaruan #{index} diabaikan: memori tidak aktif/tidak ditemukan atau sudah memiliki usulan.")
            continue
        if not content or len(content) > 1000 or content.casefold() == old["content"].strip().casefold():
            warnings.append(f"Usulan pembaruan #{index} diabaikan: isi kosong, terlalu panjang, atau tidak berubah.")
            continue
        if not is_valid_memory_update(old, category, content):
            warnings.append(f"Usulan pembaruan #{index} diabaikan: tidak cukup terkait dengan memori lama.")
            continue
        others = [memory for memory in existing if memory.get("id") != memory_id]
        if is_duplicate_memory(content, others):
            warnings.append(f"Usulan pembaruan #{index} diabaikan: isinya menduplikasi memori lain.")
            continue
        if propose_memory_update(memory_id, category, content):
            pending_ids.add(memory_id)
            proposed_updates.append({"memory_id": memory_id, "old_content": old["content"], "category": category, "content": content})
        else:
            warnings.append(f"Usulan pembaruan #{index} tidak tersimpan karena validasi database.")

    return {"new_memories": proposed_new, "updates": proposed_updates, "warnings": warnings}
