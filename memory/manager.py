import re

from memory.storage import save_memory, load_memories

STOPWORDS = {
    "aku", "saya", "kamu", "pengguna", "user",
    "yang", "dan", "di", "ke", "dari", "untuk",
    "dengan", "ini", "itu", "apa", "bagaimana",
    "apakah", "ingin", "sedang", "akan", "bisa",
    "tolong", "dong", "adalah", "sebagai", "pada",
    "dalam", "atau", "serta", "the", "is", "a",
    "an", "of", "to", "and", "my", "me"
}

def tokenize(text):
    words = re.findall(r"\b\w+\b", text.lower())

    return {
        word
        for word in words
        if len(word) > 2 and word not in STOPWORDS
    }

class MemoryManager:

    def remember(self, category, content):
        save_memory(category, content)

    def recall(self, category=None):
        return load_memories(category)

    def recall_relevant(self, query, limit=5):

        if not isinstance(query, str) or not query.strip():
            return []

        query_words = tokenize(query)

        if not query_words:
            return []

        memories = self.recall()
        scored_memories = []

        for memory in memories:

            content_words = tokenize(memory["content"])
            category_words = tokenize(memory["category"])

            memory_words = content_words | category_words

            matched_words = query_words & memory_words

            if not matched_words:
                continue

            score = len(matched_words)

            score += len(query_words & category_words) * 1.5

            normalized_query = query.lower().strip()
            normalized_content = memory["content"].lower()

            if normalized_query in normalized_content:
                score += 3

            coverage = len(matched_words) / len(query_words)
            score += coverage * 2

            if score > 0:
                scored_memories.append((score, memory))

        scored_memories.sort(
            key=lambda item: (item[0], item[1]["id"]),
            reverse=True
        )

        return [
            memory
            for score, memory in scored_memories[:limit]
        ]

    def format_memories(self, query=None):

        if query:
            memories = self.recall_relevant(query)
        else:
            memories = self.recall()

        if not memories:
            return "Tidak ada ingatan yang relevan."

        result = []

        for memory in memories:
            result.append(
                f"- [{memory['category']}] {memory['content']}"
            )

        return "\n".join(result)
