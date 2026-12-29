"""Lightweight, local memory retrieval and lifecycle intelligence.

This module intentionally uses lexical statistics and conservative heuristics.
It does not claim embedding-based semantic understanding.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Iterable

from memory.dedup import get_keywords, normalize_text

NEGATION_TERMS = {
    "tidak", "bukan", "belum", "tanpa", "enggan", "berhenti",
    "never", "not", "no", "without", "cannot", "can't", "dont", "don't",
}


def _parse_datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _most_recent_timestamp(memory):
    values = [
        _parse_datetime(memory.get("created_at")),
        _parse_datetime(memory.get("updated_at")),
        _parse_datetime(memory.get("last_accessed_at")),
    ]
    values = [value for value in values if value is not None]
    return max(values) if values else None


def _freshness_score(memory, now=None, half_life_days=60):
    timestamp = _most_recent_timestamp(memory)
    if timestamp is None:
        return 0.0
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    age_days = max(0.0, (now - timestamp).total_seconds() / 86400)
    return math.exp(-math.log(2) * age_days / half_life_days)


def rank_memories(query: str, memories: Iterable[dict], limit=5, now=None):
    """Rank active memories with BM25-style lexical relevance plus small priors."""
    if not isinstance(query, str) or not query.strip() or limit <= 0:
        return []

    query_terms = [term for term in re.findall(r"\w+", normalize_text(query))
                   if term in get_keywords(term)]
    query_terms = list(dict.fromkeys(query_terms))
    if not query_terms:
        return []

    documents = list(memories)
    if not documents:
        return []

    tokenized = []
    document_frequency = {}
    total_length = 0
    for memory in documents:
        terms = [term for term in re.findall(r"\w+", normalize_text(memory.get("content", "")))
                 if term in get_keywords(term)]
        tokenized.append(terms)
        total_length += len(terms)
        for term in set(terms):
            document_frequency[term] = document_frequency.get(term, 0) + 1

    count = len(documents)
    average_length = total_length / count if count else 0.0
    normalized_query = normalize_text(query)
    ranked = []

    for memory, terms in zip(documents, tokenized):
        term_set = set(terms)
        matched = [term for term in query_terms if term in term_set]
        if not matched:
            continue

        length = len(terms)
        bm25 = 0.0
        for term in matched:
            frequency = terms.count(term)
            df = document_frequency.get(term, 0)
            inverse_document_frequency = math.log(
                1.0 + (count - df + 0.5) / (df + 0.5)
            )
            denominator = frequency + 1.2 * (
                1.0 - 0.75 + 0.75 * (length / average_length if average_length else 0.0)
            )
            bm25 += inverse_document_frequency * (frequency * 2.2) / denominator

        coverage = len(matched) / len(query_terms)
        query_doc_jaccard = len(set(query_terms) & term_set) / max(
            1, len(set(query_terms) | term_set)
        )
        category_terms = get_keywords(memory.get("category", ""))
        category_bonus = 0.2 if set(query_terms) & category_terms else 0.0
        phrase_bonus = 1.25 if normalized_query and normalized_query in normalize_text(memory.get("content", "")) else 0.0
        importance = max(1, min(5, int(memory.get("importance") or 3)))
        importance_bonus = importance * 0.035
        freshness_bonus = _freshness_score(memory, now=now) * 0.12

        score = (
            bm25
            + coverage * 1.1
            + query_doc_jaccard * 0.7
            + category_bonus
            + phrase_bonus
            + importance_bonus
            + freshness_bonus
        )
        ranked.append((score, memory, matched))

    ranked.sort(
        key=lambda item: (
            item[0],
            int(item[1].get("importance") or 3),
            int(item[1].get("id") or 0),
        ),
        reverse=True,
    )

    results = []
    for score, memory, matched in ranked[:limit]:
        item = dict(memory)
        item["_relevance_score"] = round(score, 4)
        item["_matched_terms"] = matched
        results.append(item)
    return results


def related_memories(memory_id: int, memories: Iterable[dict], limit=5, min_shared_terms=2):
    """Find likely topic neighbors using conservative lexical overlap."""
    items = list(memories)
    source = next((item for item in items if item.get("id") == memory_id), None)
    if source is None or limit <= 0:
        return []

    source_terms = get_keywords(source.get("content", ""))
    if not source_terms:
        return []

    related = []
    for candidate in items:
        if candidate.get("id") == memory_id:
            continue
        candidate_terms = get_keywords(candidate.get("content", ""))
        shared = source_terms & candidate_terms
        if len(shared) < min_shared_terms:
            continue
        union = source_terms | candidate_terms
        jaccard = len(shared) / len(union) if union else 0.0
        containment = len(shared) / min(len(source_terms), len(candidate_terms))
        same_category = source.get("category") == candidate.get("category")
        if jaccard < 0.12 and containment < 0.35:
            continue
        related.append((jaccard + containment * 0.25 + (0.05 if same_category else 0), candidate, shared))

    related.sort(key=lambda item: (item[0], int(item[1].get("importance") or 3)), reverse=True)
    results = []
    for score, memory, shared in related[:limit]:
        item = dict(memory)
        item["_relation_score"] = round(score, 4)
        item["_shared_terms"] = sorted(shared)
        results.append(item)
    return results


def find_potential_conflicts(memories: Iterable[dict], limit=50):
    """Return review candidates, never automatic conflict decisions."""
    active = [item for item in memories if item.get("status", "active") == "active"]
    candidates = []
    for index, first in enumerate(active):
        first_terms = get_keywords(first.get("content", ""))
        if len(first_terms) < 2:
            continue
        first_normalized = normalize_text(first.get("content", ""))
        first_negated = bool(set(first_normalized.split()) & NEGATION_TERMS)
        first_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", first_normalized))

        for second in active[index + 1:]:
            if first.get("category") != second.get("category"):
                continue
            second_terms = get_keywords(second.get("content", ""))
            if len(second_terms) < 2:
                continue
            shared = first_terms & second_terms
            if len(shared) < 2:
                continue
            containment = len(shared) / min(len(first_terms), len(second_terms))
            jaccard = len(shared) / len(first_terms | second_terms)
            if containment < 0.5 and jaccard < 0.3:
                continue

            second_normalized = normalize_text(second.get("content", ""))
            second_negated = bool(set(second_normalized.split()) & NEGATION_TERMS)
            second_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", second_normalized))
            reason = None
            if first_negated != second_negated:
                reason = "Penanda negasi berbeda pada topik yang mirip."
            elif first_numbers and second_numbers and first_numbers != second_numbers:
                reason = "Nilai angka berbeda pada topik yang mirip."

            if reason:
                candidates.append({
                    "memory_a": first,
                    "memory_b": second,
                    "reason": reason,
                    "shared_terms": sorted(shared),
                    "similarity": round(jaccard, 4),
                })

    candidates.sort(key=lambda item: item["similarity"], reverse=True)
    return candidates[:max(0, limit)]


def find_stale_memories(memories: Iterable[dict], days=90, now=None):
    """List inactive memories for review; this function never archives them."""
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise ValueError("Batas hari harus berupa angka.")
    if days < 1 or days > 3650:
        raise ValueError("Batas hari harus berada di antara 1 dan 3650.")

    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    stale = []
    for memory in memories:
        if memory.get("status", "active") != "active":
            continue
        timestamp = _most_recent_timestamp(memory)
        if timestamp is None:
            continue
        inactive_days = max(0, int((now - timestamp).total_seconds() // 86400))
        if inactive_days >= days:
            item = dict(memory)
            item["_inactive_days"] = inactive_days
            stale.append(item)
    stale.sort(key=lambda item: item["_inactive_days"], reverse=True)
    return stale
