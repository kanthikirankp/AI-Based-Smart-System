import os
import json
import re
from typing import List, Dict, Any, Tuple

import httpx

from duplicate_detector import tokenize


def _local_ai_score(
    question: Dict[str, Any],
    ai_focus: str,
    blueprint: Dict[str, Any],
) -> float:
    """
    Deterministic intelligent scoring engine used locally (or blended with LLM output).
    Scores questions based on focus keywords, learning outcome priority,
    tag richness, and pedagogical clarity.
    """
    score = 50.0
    focus_tokens = set(tokenize(ai_focus)) if ai_focus else set()
    q_text = " ".join(
        [
            question.get("text", ""),
            question.get("topic", ""),
            " ".join(question.get("tags") or []),
            question.get("question_type", ""),
            question.get("learning_outcome", ""),
        ]
    )
    q_tokens = set(tokenize(q_text))

    if focus_tokens:
        overlap = len(focus_tokens & q_tokens)
        score += min(overlap * 14.0, 35.0)

    # Bonus for covering required learning outcomes
    req_los = set(blueprint.get("required_learning_outcomes") or [])
    if question.get("learning_outcome") in req_los:
        score += 8.0

    # Bonus for well-tagged questions
    tags = question.get("tags") or []
    score += min(len(tags) * 2.0, 8.0)

    # Slight bonus for preferred question types
    qtype_targets = blueprint.get("question_type_distribution") or {}
    if qtype_targets.get(question.get("question_type", ""), 0) > 0:
        score += 10.0

    return round(min(score, 100.0), 2)


def _call_gemini_ranking(
    candidates: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
    ai_focus: str,
    api_key: str,
) -> Dict[int, float]:
    model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    compact = [
        {
            "id": q["id"],
            "unit": q["unit"],
            "marks": q["marks"],
            "difficulty": q["difficulty"],
            "type": q["question_type"],
            "co": q["learning_outcome"],
            "topic": q["topic"],
            "text": q["text"][:180],
        }
        for q in candidates[:80]
    ]

    prompt = (
        "You are an expert university exam paper curator. "
        "Score each candidate question from 0 to 100 for inclusion in an exam paper.\n"
        f"Subject: {blueprint.get('subject')}\n"
        f"Blueprint: {blueprint.get('name')}, Total Marks: {blueprint.get('total_marks')}\n"
        f"Teacher Focus / Preference: {ai_focus or 'Balanced conceptual clarity, real-world relevance, and analytical depth'}\n"
        f"Candidates JSON: {json.dumps(compact)}\n"
        "Respond ONLY with a valid JSON object mapping string question id to numeric score (0-100), e.g. {\"1\": 88, \"2\": 74}."
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }

    with httpx.Client(timeout=12.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        match = re.search(r"\{[\s\S]*\}", raw_text)
        parsed = json.loads(match.group(0) if match else raw_text)
        return {int(k): float(v) for k, v in parsed.items() if str(k).isdigit()}


def _call_openai_ranking(
    candidates: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
    ai_focus: str,
    api_key: str,
) -> Dict[int, float]:
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    url = "https://api.openai.com/v1/chat/completions"

    compact = [
        {
            "id": q["id"],
            "unit": q["unit"],
            "marks": q["marks"],
            "difficulty": q["difficulty"],
            "type": q["question_type"],
            "co": q["learning_outcome"],
            "topic": q["topic"],
            "text": q["text"][:180],
        }
        for q in candidates[:80]
    ]

    prompt = (
        f"Score each candidate question (0-100) for a balanced {blueprint.get('total_marks')}-mark "
        f"exam on {blueprint.get('subject')}. Teacher focus: {ai_focus or 'Balanced conceptual & analytical quality'}. "
        f"Return ONLY a JSON object mapping id -> score.\nCandidates: {json.dumps(compact)}"
    )

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
    }

    with httpx.Client(timeout=12.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        raw_text = resp.json()["choices"][0]["message"]["content"]
        match = re.search(r"\{[\s\S]*\}", raw_text)
        parsed = json.loads(match.group(0) if match else raw_text)
        return {int(k): float(v) for k, v in parsed.items() if str(k).isdigit()}


def rank_questions_with_ai(
    candidates: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
    ai_focus: str = "",
    use_live_ai: bool = True,
) -> Tuple[Dict[int, float], str, str]:
    """
    Returns (scores_by_id, ai_mode_label, note).
    Uses live Gemini/OpenAI API if configured, gracefully falling back to
    the deterministic Smart Local Scoring Engine if unavailable.
    """
    base_scores = {
        int(q["id"]): _local_ai_score(q, ai_focus, blueprint) for q in candidates
    }

    if not use_live_ai:
        return base_scores, "Smart Local Scoring Engine", "Live LLM bypassed by teacher setting."

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    if gemini_key:
        try:
            llm_scores = _call_gemini_ranking(candidates, blueprint, ai_focus, gemini_key)
            for qid, s in llm_scores.items():
                if qid in base_scores:
                    base_scores[qid] = round(0.65 * s + 0.35 * base_scores[qid], 2)
            return base_scores, "Gemini LLM + Quota Hybrid", "Ranked candidates using live Gemini API."
        except Exception as exc:
            return (
                base_scores,
                "Smart Local Scoring Engine (Fallback)",
                f"Gemini API unavailable ({type(exc).__name__}); used local semantic ranking.",
            )

    if openai_key:
        try:
            llm_scores = _call_openai_ranking(candidates, blueprint, ai_focus, openai_key)
            for qid, s in llm_scores.items():
                if qid in base_scores:
                    base_scores[qid] = round(0.65 * s + 0.35 * base_scores[qid], 2)
            return base_scores, "OpenAI LLM + Quota Hybrid", "Ranked candidates using live OpenAI API."
        except Exception as exc:
            return (
                base_scores,
                "Smart Local Scoring Engine (Fallback)",
                f"OpenAI API unavailable ({type(exc).__name__}); used local semantic ranking.",
            )

    return (
        base_scores,
        "Smart Local Scoring Engine",
        "No external LLM key configured; using intelligent local semantic & diversity scoring.",
    )
