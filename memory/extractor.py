
import json
import re

from providers.model_router import generate_response

from memory.storage import (
    propose_memory,
    propose_memory_update,
    load_memories,
    load_pending_memories,
    load_pending_updates
)


STOPWORDS = {
    "pengguna", "user", "adalah", "sedang",
    "ingin", "yang", "dan", "dengan", "untuk",
    "dari", "pada", "dalam", "atau", "serta",
    "the", "is", "a", "an", "of", "to", "and",
    "aku", "saya", "mau", "tetap", "lebih",
    "tidak", "terlalu", "saja", "agar", "bisa",
    "kamu", "ini", "itu", "akan", "telah",
    "sudah", "dapat", "oleh", "sebagai",
    "sekarang", "mulai", "juga", "dengan"
}


def get_keywords(text):

    words = re.findall(r"\b\w+\b", text.lower())

    return {
        word
        for word in words
        if len(word) > 2 and word not in STOPWORDS
    }


def calculate_similarity(text_a, text_b):

    words_a = get_keywords(text_a)
    words_b = get_keywords(text_b)

    if not words_a or not words_b:
        return 0

    intersection = words_a & words_b
    union = words_a | words_b

    jaccard = len(intersection) / len(union)

    containment = len(intersection) / min(
        len(words_a),
        len(words_b)
    )

    return max(jaccard, containment)


def is_duplicate_memory(content, existing_memories):

    normalized_content = content.strip().lower()
    content_words = get_keywords(content)

    for memory in existing_memories:

        existing_content = memory["content"].strip().lower()

        if normalized_content == existing_content:
            return True

        existing_words = get_keywords(existing_content)
        matched_words = content_words & existing_words

        if len(matched_words) < 2:
            continue

        similarity = calculate_similarity(
            content,
            existing_content
        )

        if similarity >= 0.85:
            return True

    return False


def is_valid_memory_update(
    old_memory,
    new_category,
    new_content
):

    if new_category != old_memory["category"]:
        return False

    old_words = get_keywords(old_memory["content"])
    new_words = get_keywords(new_content)

    if not old_words or not new_words:
        return False

    matched_words = old_words & new_words

    # Minimal satu kata kunci yang sama.
    # Kemiripan topik tetap diperiksa di bawah.
    if len(matched_words) < 1:
        return False

    similarity = calculate_similarity(
        old_memory["content"],
        new_content
    )

    if similarity < 0.15:
        return False

    return True


def extract_memories(user_input):

    saved_memories = load_memories()
    pending_memories = load_pending_memories()
    pending_updates = load_pending_updates()

    memory_context = json.dumps(
        saved_memories,
        ensure_ascii=False
    )

    pending_context = json.dumps(
        pending_memories,
        ensure_ascii=False
    )

    update_context = json.dumps(
        pending_updates,
        ensure_ascii=False
    )

    messages = [
        {
            "role": "system",
            "content": """
You are the Memory Intelligence system of Kriwil AI.

Analyze the user's latest message.

Your task is to identify:
1. New information worth remembering.
2. Changes or additions to existing memories.

Available categories:
- profile
- preferences
- project
- goals

MEMORY UPDATE RULES:

- Read every saved memory ID, category, and content carefully.
- Before proposing an update, verify that the selected
  memory ID belongs to the correct category.
- The proposed category MUST exactly match the category
  of the selected memory.
- Never select a profile memory for preferences.
- Never select a project memory for preferences.
- Never select a memory just because its ID is available.
- Match memories based on their actual subject and meaning.
- If no relevant memory exists, create a new memory.
- Never invent or guess memory IDs.
- Never update unrelated memories.
- Never update memories that already have pending updates.
- Preserve the original information when updating.

EXAMPLE:

Existing memory:
ID 3, category project:
"The user is developing Kriwil AI using Python."

New user information:
"Kriwil AI now has a long-term memory system."

Expected result:
Update memory ID 3 with:
"The user is developing Kriwil AI using Python and
has implemented a long-term memory system."

Do NOT create a separate memory for this information.

Another example:

Existing memory:
ID 5, category project:
"Kriwil AI plans to support several AI providers."

New user information:
"The user is now integrating free AI providers."

Expected result:
Update memory ID 5 if the information clearly refers
to the same provider integration plan.

Return valid JSON only.

Required format:

{
    "new_memories": [
        {
            "category": "project",
            "content": "New information."
        }
    ],
    "updates": [
        {
            "memory_id": 3,
            "category": "project",
            "content": "Updated information."
        }
    ]
}

If there are no new memories or updates, use empty arrays.
"""
        },
        {
            "role": "user",
            "content": (
                f"USER MESSAGE:\n{user_input}\n\n"
                f"SAVED MEMORIES:\n{memory_context}\n\n"
                f"PENDING NEW MEMORIES:\n{pending_context}\n\n"
                f"PENDING UPDATES:\n{update_context}"
            )
        }
    ]

    response = generate_response(
        messages,
        task="structured"
    )

    response = response.strip()

    response = re.sub(
        r"^```(?:json)?\s*",
        "",
        response
    )

    response = re.sub(
        r"\s*```$",
        "",
        response
    )

    try:
        result = json.loads(response)

    except (json.JSONDecodeError, TypeError):
        return {
            "new_memories": [],
            "updates": []
        }

    if not isinstance(result, dict):
        return {
            "new_memories": [],
            "updates": []
        }

    new_memories = result.get("new_memories", [])
    updates = result.get("updates", [])

    if not isinstance(new_memories, list):
        new_memories = []

    if not isinstance(updates, list):
        updates = []

    allowed_categories = {
        "profile",
        "preferences",
        "project",
        "goals"
    }

    existing_memories = (
        saved_memories + pending_memories
    )

    proposed_memories = []

    for memory in new_memories:

        if not isinstance(memory, dict):
            continue

        category = memory.get("category")
        content = memory.get("content")

        if not isinstance(category, str):
            continue

        if category not in allowed_categories:
            continue

        if not isinstance(content, str):
            continue

        content = content.strip()

        if not content:
            continue

        if is_duplicate_memory(
            content,
            existing_memories
        ):
            continue

        propose_memory(category, content)

        new_memory = {
            "category": category,
            "content": content
        }

        existing_memories.append(new_memory)
        proposed_memories.append(new_memory)

    saved_by_id = {
        memory["id"]: memory
        for memory in saved_memories
    }

    pending_update_ids = {
        update["memory_id"]
        for update in pending_updates
    }

    proposed_updates = []

    for update in updates:

        if not isinstance(update, dict):
            continue

        memory_id = update.get("memory_id")
        category = update.get("category")
        content = update.get("content")

        if (
            not isinstance(memory_id, int)
            or isinstance(memory_id, bool)
        ):
            continue

        if not isinstance(category, str):
            continue

        if category not in allowed_categories:
            continue

        if not isinstance(content, str):
            continue

        content = content.strip()

        if not content:
            continue

        old_memory = saved_by_id.get(memory_id)

        if old_memory is None:
            continue

        if memory_id in pending_update_ids:
            continue

        if content.lower() == old_memory["content"].strip().lower():
            continue

        if not is_valid_memory_update(
            old_memory,
            category,
            content
        ):
            continue

        other_memories = [
            memory
            for memory in existing_memories
            if memory.get("id") != memory_id
        ]

        if is_duplicate_memory(content, other_memories):
            continue

        propose_memory_update(
            memory_id,
            category,
            content
        )

        pending_update_ids.add(memory_id)

        proposed_updates.append({
            "memory_id": memory_id,
            "old_content": old_memory["content"],
            "category": category,
            "content": content
        })

    return {
        "new_memories": proposed_memories,
        "updates": proposed_updates
    }
