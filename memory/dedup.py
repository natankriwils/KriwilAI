"""Conservative lexical near-duplicate and update validation helpers.

This module does not claim true semantic understanding; it combines normalized
text, token overlap and containment to catch likely paraphrase duplicates.
"""
import re
import unicodedata
from difflib import SequenceMatcher

STOPWORDS = {
    "yang", "dan", "untuk", "dengan", "dari", "pada", "adalah", "ini", "itu",
    "user", "pengguna", "the", "and", "for", "with", "a", "an", "of", "to",
    "aku", "saya", "kamu", "sedang", "ingin", "akan", "bisa", "dapat", "sebagai",
}


def normalize_text(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(re.findall(r"[\w]+", value))


def get_keywords(value):
    return {word for word in normalize_text(value).split() if len(word) > 2 and word not in STOPWORDS}


def similarity(text_a, text_b):
    a, b = get_keywords(text_a), get_keywords(text_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_near_duplicate(text_a, text_b):
    norm_a, norm_b = normalize_text(text_a), normalize_text(text_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    a, b = get_keywords(text_a), get_keywords(text_b)
    if not a or not b:
        return False
    shared = len(a & b)
    jaccard = shared / len(a | b)
    containment = shared / min(len(a), len(b))
    # Require several meaningful shared terms to avoid generic-word collisions.
    if shared >= 3 and (jaccard >= 0.68 or containment >= 0.86):
        return True
    # Character similarity is only a fallback for small wording/inflection changes.
    return SequenceMatcher(None, norm_a, norm_b).ratio() >= 0.93 and shared >= 2


def is_valid_update(old_category, old_content, new_category, new_content):
    if new_category != old_category:
        return False
    old_words, new_words = get_keywords(old_content), get_keywords(new_content)
    if len(old_words) < 2 or len(new_words) < 2:
        return False
    overlap = old_words & new_words
    return len(overlap) >= 2 and len(overlap) / min(len(old_words), len(new_words)) >= 0.35
