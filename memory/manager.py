from memory.storage import load_memories, save_memory, get_memory
from memory.intelligence import (
    rank_memories,
    related_memories,
    find_potential_conflicts,
    find_stale_memories,
)


class MemoryManager:
    def remember(self, category, content):
        # Kept for backwards compatibility; normal extraction uses approval proposals.
        return save_memory(category, content)

    def recall(self, category=None):
        return load_memories(category)

    def recall_relevant(self, query, limit=5):
        if not isinstance(query, str) or not query.strip() or limit <= 0:
            return []
        selected = rank_memories(query, self.recall(), limit=limit)
        # Update last-access metadata only for memories actually returned.
        touched = []
        for memory in selected:
            current = get_memory(memory["id"])
            if current:
                current["_relevance_score"] = memory["_relevance_score"]
                current["_matched_terms"] = memory["_matched_terms"]
                touched.append(current)
        return touched

    def build_context(self, query, max_memories=6, max_chars=1800):
        """Build a bounded memory context and touch only memories included in it."""
        if not isinstance(query, str) or not query.strip():
            return "Tidak ada ingatan yang relevan."
        if max_memories < 1 or max_chars < 80:
            return "Tidak ada ingatan yang relevan."

        ranked = rank_memories(query, self.recall(), limit=max_memories)
        if not ranked:
            return "Tidak ada ingatan yang relevan."

        lines = []
        used = 0
        included_ids = []
        for memory in ranked:
            line = f"- [{memory['category']}] {memory['content']}"
            remaining = max_chars - used
            if len(line) > remaining:
                if not lines and remaining >= 80:
                    line = line[:remaining - 1].rstrip() + "…"
                else:
                    continue
            if len(line) > remaining:
                continue
            lines.append(line)
            used += len(line) + 1
            included_ids.append(memory["id"])
            if len(lines) >= max_memories or used >= max_chars:
                break

        for memory_id in included_ids:
            get_memory(memory_id)
        return "\n".join(lines) if lines else "Tidak ada ingatan yang relevan."

    def format_memories(self, query=None, limit=6, max_chars=1800):
        """Backward-compatible formatter used by the agent system prompt."""
        if query:
            return self.build_context(query, max_memories=limit, max_chars=max_chars)
        memories = self.recall()[:min(limit, 5)]
        if not memories:
            return "Tidak ada ingatan yang relevan."
        lines = []
        used = 0
        for memory in memories:
            line = f"- [{memory['category']}] {memory['content']}"
            if used + len(line) + 1 > max_chars:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines) if lines else "Tidak ada ingatan yang relevan."

    def find_related(self, memory_id, limit=5):
        return related_memories(memory_id, self.recall(), limit=limit)

    def find_conflicts(self, limit=50):
        return find_potential_conflicts(self.recall(), limit=limit)

    def find_stale(self, days=90):
        return find_stale_memories(self.recall(), days=days)
