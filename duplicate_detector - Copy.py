import re
import math
from collections import Counter
from difflib import SequenceMatcher
from typing import List, Dict, Any, Tuple

import numpy as np

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "as",
    "and", "or", "but", "if", "then", "than", "that", "this", "these",
    "those", "it", "its", "into", "about", "what", "which", "who", "how",
    "why", "when", "where", "do", "does", "did", "can", "could", "will",
    "would", "shall", "should", "may", "might", "between", "using", "given",
    "any", "all", "each", "two", "three", "briefly", "clearly", "suitably",
}


def normalize_text(text: str) -> str:
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str) -> List[str]:
    norm = normalize_text(text)
    tokens = [t for t in norm.split() if len(t) > 1 and t not in STOPWORDS]
    # Add bigrams for better phrase matching
    bigrams = [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    return tokens + bigrams


def _tfidf_vectors(texts: List[str]) -> Tuple[np.ndarray, List[str]]:
    tokenized = [tokenize(t) for t in texts]
    n_docs = len(tokenized)
    if n_docs == 0:
        return np.zeros((0, 0)), []

    df: Counter = Counter()
    for toks in tokenized:
        for tok in set(toks):
            df[tok] += 1

    vocab = sorted(df.keys())
    vocab_idx = {tok: i for i, tok in enumerate(vocab)}
    n_vocab = len(vocab)
    if n_vocab == 0:
        return np.zeros((n_docs, 0)), vocab

    mat = np.zeros((n_docs, n_vocab), dtype=np.float32)
    for row, toks in enumerate(tokenized):
        counts = Counter(toks)
        total = max(len(toks), 1)
        for tok, cnt in counts.items():
            idx = vocab_idx[tok]
            tf = cnt / total
            idf = math.log((1 + n_docs) / (1 + df[tok])) + 1.0
            mat[row, idx] = tf * idf

    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    mat = mat / norms
    return mat, vocab


def pair_similarity(text_a: str, text_b: str) -> float:
    na = normalize_text(text_a)
    nb = normalize_text(text_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = SequenceMatcher(None, na, nb).ratio()

    ta = set(tokenize(text_a))
    tb = set(tokenize(text_b))
    if not ta or not tb:
        return round(seq_ratio, 4)
    jaccard = len(ta & tb) / max(len(ta | tb), 1)

    # Blend sequence similarity and lexical/bigram overlap
    blended = 0.55 * seq_ratio + 0.45 * jaccard
    return round(min(max(blended, 0.0), 1.0), 4)


def detect_duplicates_in_list(
    questions: List[Dict[str, Any]],
    threshold: float = 0.72,
) -> Dict[str, Any]:
    """
    Detects both exact duplicates and near-duplicate/paraphrased questions.
    Returns duplicate pairs with similarity percentage and summary stats.
    """
    n = len(questions)
    if n < 2:
        return {
            "total_checked": n,
            "duplicate_pair_count": 0,
            "exact_count": 0,
            "near_count": 0,
            "affected_question_ids": [],
            "pairs": [],
        }

    texts = [q.get("text", "") for q in questions]
    norms = [normalize_text(t) for t in texts]
    mat, _ = _tfidf_vectors(texts)
    cos_sim = mat @ mat.T if mat.shape[1] > 0 else np.zeros((n, n))

    pairs = []
    affected_ids = set()
    exact_count = 0
    near_count = 0

    for i in range(n):
        for j in range(i + 1, n):
            qi, qj = questions[i], questions[j]
            if norms[i] and norms[i] == norms[j]:
                sim = 1.0
                match_type = "exact"
            else:
                cosine = float(cos_sim[i, j])
                # Sequence ratio only when cosine shows some overlap or lengths close
                if cosine >= threshold * 0.65:
                    seq = SequenceMatcher(None, norms[i], norms[j]).ratio()
                    sim = max(cosine, 0.5 * seq + 0.5 * cosine)
                else:
                    # Short questions can still have high sequence overlap
                    min_len = min(len(norms[i]), len(norms[j]))
                    max_len = max(len(norms[i]), len(norms[j]), 1)
                    if min_len / max_len >= 0.7:
                        seq = SequenceMatcher(None, norms[i], norms[j]).ratio()
                        sim = max(cosine, seq * 0.92)
                    else:
                        sim = cosine
                match_type = "near"

            if sim >= threshold:
                if match_type == "exact":
                    exact_count += 1
                else:
                    near_count += 1
                affected_ids.add(qi.get("id"))
                affected_ids.add(qj.get("id"))
                pairs.append(
                    {
                        "question_a": {
                            "id": qi.get("id"),
                            "question_code": qi.get("question_code", ""),
                            "text": qi.get("text", ""),
                            "unit": qi.get("unit"),
                            "marks": qi.get("marks"),
                            "difficulty": qi.get("difficulty"),
                            "subject": qi.get("subject", ""),
                        },
                        "question_b": {
                            "id": qj.get("id"),
                            "question_code": qj.get("question_code", ""),
                            "text": qj.get("text", ""),
                            "unit": qj.get("unit"),
                            "marks": qj.get("marks"),
                            "difficulty": qj.get("difficulty"),
                            "subject": qj.get("subject", ""),
                        },
                        "similarity": round(float(sim) * 100, 1),
                        "match_type": match_type,
                    }
                )

    pairs.sort(key=lambda p: p["similarity"], reverse=True)
    return {
        "total_checked": n,
        "duplicate_pair_count": len(pairs),
        "exact_count": exact_count,
        "near_count": near_count,
        "affected_question_ids": sorted([x for x in affected_ids if x is not None]),
        "pairs": pairs,
    }


def is_too_similar_to_any(
    candidate_text: str,
    selected_texts: List[str],
    threshold: float = 0.78,
) -> Tuple[bool, float]:
    cand_norm = normalize_text(candidate_text)
    max_sim = 0.0
    for sel in selected_texts:
        sel_norm = normalize_text(sel)
        if cand_norm and cand_norm == sel_norm:
            return True, 1.0
        sim = pair_similarity(candidate_text, sel)
        if sim > max_sim:
            max_sim = sim
        if sim >= threshold:
            return True, sim
    return False, max_sim
