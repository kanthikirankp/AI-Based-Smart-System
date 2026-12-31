import random
import time
from collections import defaultdict
from typing import List, Dict, Any, Tuple, Optional

from ai_engine import rank_questions_with_ai
from duplicate_detector import is_too_similar_to_any
from quota_checker import validate_paper_against_blueprint


def check_bank_feasibility(
    bank: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Fast pre-generation feasibility audit comparing the blueprint requirements
    against the eligible questions available in the database.
    """
    total_target = int(blueprint.get("total_marks", 50))
    unit_targets = {int(k): int(v) for k, v in (blueprint.get("unit_marks") or {}).items()}
    diff_targets = {str(k): int(v) for k, v in (blueprint.get("difficulty_distribution") or {}).items()}
    marks_targets = {
        int(k): int(v) for k, v in (blueprint.get("marks_distribution") or {}).items() if int(v) > 0
    }
    qtype_targets = {
        str(k): int(v) for k, v in (blueprint.get("question_type_distribution") or {}).items() if int(v) > 0
    }
    required_los = [lo for lo in (blueprint.get("required_learning_outcomes") or []) if lo]
    strict_diff = bool(blueprint.get("strict_difficulty", True))
    strict_qt = bool(blueprint.get("strict_question_types", False))

    issues = []
    warnings = []
    suggestions = []

    bank_total_marks = sum(int(q.get("marks", 0)) for q in bank)
    if bank_total_marks < total_target:
        issues.append(
            f"Question bank has only {bank_total_marks} marks of eligible questions, but blueprint requires {total_target} marks."
        )
        suggestions.append(f"Add at least {total_target - bank_total_marks} marks of questions to this subject.")

    # Marks distribution sum vs total marks
    marks_sum = sum(m * c for m, c in marks_targets.items())
    if marks_sum != total_target:
        issues.append(
            f"Blueprint configuration conflict: Section question counts sum to {marks_sum} marks, not {total_target} marks."
        )
        suggestions.append("Adjust Section A/B/C question counts so their marks equal Total Marks.")

    unit_sum = sum(unit_targets.values())
    if unit_sum != total_target:
        issues.append(
            f"Blueprint configuration conflict: Unit-wise marks sum to {unit_sum}, not {total_target}."
        )
        suggestions.append("Adjust unit-wise marks so they add up exactly to Total Marks.")

    diff_sum = sum(diff_targets.values())
    if diff_sum != total_target:
        issues.append(
            f"Blueprint configuration conflict: Difficulty marks sum to {diff_sum}, not {total_target}."
        )
        suggestions.append("Adjust Easy + Medium + Hard marks so they add up exactly to Total Marks.")

    # Per-unit availability
    unit_summary = []
    for u, req in sorted(unit_targets.items()):
        u_qs = [q for q in bank if int(q.get("unit", 0)) == u]
        avail = sum(int(q.get("marks", 0)) for q in u_qs)
        ok = avail >= req
        if not ok:
            issues.append(
                f"Unit {u} requires {req} marks, but only {avail} marks of eligible questions are available."
            )
            suggestions.append(
                f"Add at least {req - avail} marks of questions to Unit {u}, or reduce Unit {u}'s quota to {avail} marks."
            )
        # Also verify exact subset sum exists for this unit's required marks using available marks tiers
        elif req > 0:
            allowed_tiers = set(marks_targets.keys())
            u_tier_marks = [int(q.get("marks", 0)) for q in u_qs if int(q.get("marks", 0)) in allowed_tiers]
            possible = {0}
            for m in u_tier_marks:
                possible |= {p + m for p in list(possible) if p + m <= req}
            if req not in possible:
                tier_str = ", ".join(f"{t}M" for t in sorted(allowed_tiers))
                issues.append(
                    f"Unit {u} requires exactly {req} marks, which cannot be formed using available eligible questions ({tier_str})."
                )
                suggestions.append(
                    f"Add matching mark-tier questions ({tier_str}) to Unit {u} or adjust Unit {u}'s quota."
                )
                ok = False
        unit_summary.append({"unit": u, "required": req, "available": avail, "count": len(u_qs), "ok": ok})

    # Per-marks-tier availability
    marks_summary = []
    for m, req_cnt in sorted(marks_targets.items()):
        avail_cnt = sum(1 for q in bank if int(q.get("marks", 0)) == m)
        ok = avail_cnt >= req_cnt
        if not ok:
            issues.append(
                f"Section requires {req_cnt} question(s) of {m} marks, but only {avail_cnt} eligible question(s) are available."
            )
            suggestions.append(f"Add {req_cnt - avail_cnt} more {m}-mark question(s) to the question bank.")
        marks_summary.append({"marks": m, "required": req_cnt, "available": avail_cnt, "ok": ok})

    # Difficulty availability + exact subset-sum check when strict
    diff_summary = []
    allowed_tiers = set(marks_targets.keys())
    for d, req in diff_targets.items():
        d_qs = [q for q in bank if str(q.get("difficulty", "")) == d]
        avail = sum(int(q.get("marks", 0)) for q in d_qs)
        ok = avail >= req
        if not ok:
            msg = f"Difficulty '{d}' requires {req} marks, but only {avail} marks of eligible '{d}' questions are available."
            if strict_diff:
                issues.append(msg)
                suggestions.append(f"Add {req - avail} marks of '{d}' questions or disable strict difficulty matching.")
            else:
                warnings.append(msg)
        elif strict_diff and req > 0 and allowed_tiers:
            d_tier_marks = [int(q.get("marks", 0)) for q in d_qs if int(q.get("marks", 0)) in allowed_tiers]
            possible = {0}
            for m in d_tier_marks:
                possible |= {p + m for p in list(possible) if p + m <= req}
            if req not in possible:
                avail_tiers = sorted({int(q.get("marks", 0)) for q in d_qs if int(q.get("marks", 0)) in allowed_tiers})
                tier_str = ", ".join(f"{t}M" for t in avail_tiers) or "none"
                issues.append(
                    f"Difficulty '{d}' requires exactly {req} marks, which cannot be formed using available '{d}' mark tiers ({tier_str})."
                )
                suggestions.append(
                    f"Adjust '{d}' marks to a sum achievable with {tier_str}, or add matching '{d}' questions, or disable strict difficulty matching."
                )
                ok = False
        diff_summary.append({"difficulty": d, "required": req, "available": avail, "ok": ok})

    # Question type availability
    qt_summary = []
    for qt, req_cnt in qtype_targets.items():
        avail_cnt = sum(1 for q in bank if str(q.get("question_type", "")) == qt)
        ok = avail_cnt >= req_cnt
        if not ok:
            msg = f"Question type '{qt}' requires {req_cnt} question(s), but only {avail_cnt} eligible question(s) exist."
            if strict_qt:
                issues.append(msg)
                suggestions.append(f"Add {req_cnt - avail_cnt} more '{qt}' question(s) or switch question type enforcement to flexible.")
            else:
                warnings.append(msg)
        qt_summary.append({"question_type": qt, "required": req_cnt, "available": avail_cnt, "ok": ok})

    # Learning outcomes availability
    lo_summary = []
    for lo in required_los:
        avail_cnt = sum(1 for q in bank if str(q.get("learning_outcome", "")) == lo)
        ok = avail_cnt > 0
        if not ok:
            warnings.append(f"No questions tagged with learning outcome '{lo}' exist in the eligible pool.")
            suggestions.append(f"Tag at least one question with '{lo}' or update required learning outcomes.")
        lo_summary.append({"learning_outcome": lo, "available": avail_cnt, "ok": ok})

    return {
        "feasible": len(issues) == 0,
        "status": "red" if issues else ("yellow" if warnings else "green"),
        "bank_question_count": len(bank),
        "bank_total_marks": bank_total_marks,
        "issues": list(dict.fromkeys(issues)),
        "warnings": list(dict.fromkeys(warnings)),
        "suggestions": list(dict.fromkeys(suggestions)),
        "unit_summary": unit_summary,
        "marks_summary": marks_summary,
        "difficulty_summary": diff_summary,
        "question_type_summary": qt_summary,
        "learning_outcome_summary": lo_summary,
    }


def _solve_exact_paper(
    candidates: List[Dict[str, Any]],
    scores: Dict[int, float],
    blueprint: Dict[str, Any],
    rng: random.Random,
    time_limit_sec: float = 2.5,
    strict_diff: bool = True,
    strict_qt: bool = False,
) -> Tuple[Optional[List[Dict[str, Any]]], bool, int]:
    """
    Backtracking CSP solver with MRV slot ordering & duplicate prevention.
    Slots are defined by exact mark tiers (e.g. 2x10M, 4x5M, 5x2M).
    Returns (selected_questions_or_None, exact_satisfied, nodes_explored).
    """
    marks_targets = {
        int(k): int(v) for k, v in (blueprint.get("marks_distribution") or {}).items() if int(v) > 0
    }
    unit_targets = {int(k): int(v) for k, v in (blueprint.get("unit_marks") or {}).items()}
    diff_targets = {str(k): int(v) for k, v in (blueprint.get("difficulty_distribution") or {}).items()}
    qtype_targets = {
        str(k): int(v) for k, v in (blueprint.get("question_type_distribution") or {}).items() if int(v) > 0
    }
    req_los = set(blueprint.get("required_learning_outcomes") or [])
    sim_threshold = float(blueprint.get("similarity_threshold", 0.78))
    allow_near_dups = bool(blueprint.get("allow_near_duplicates", False))

    # Build slots largest-marks-first (tightest constraints first!)
    slots: List[int] = []
    for m in sorted(marks_targets.keys(), reverse=True):
        slots.extend([m] * marks_targets[m])

    n_slots = len(slots)
    if n_slots == 0:
        return None, False, 0

    by_marks: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for q in candidates:
        by_marks[int(q["marks"])].append(q)

    # Pre-sort pools by AI score + slight jitter for diverse regenerations
    for m in by_marks:
        by_marks[m].sort(
            key=lambda q: scores.get(int(q["id"]), 50.0) + rng.uniform(-6.0, 6.0),
            reverse=True,
        )

    unit_rem = dict(unit_targets)
    diff_rem = dict(diff_targets)
    diff_tol = 0 if strict_diff else 5
    start = time.monotonic()
    nodes = 0
    best_partial: List[Dict[str, Any]] = []
    best_partial_score = -1e9

    selected: List[Dict[str, Any]] = []
    selected_ids = set()
    selected_texts: List[str] = []
    selected_topics: Dict[str, int] = defaultdict(int)
    lo_counts: Dict[str, int] = defaultdict(int)
    qt_counts: Dict[str, int] = defaultdict(int)

    # Precompute suffix remaining marks sums for pruning
    suffix_marks = [0] * (n_slots + 1)
    for idx in range(n_slots - 1, -1, -1):
        suffix_marks[idx] = suffix_marks[idx + 1] + slots[idx]

    def can_still_satisfy(slot_idx: int) -> bool:
        # Check remaining unit deficits fit in remaining marks
        rem_total = suffix_marks[slot_idx]
        pos_unit_need = sum(max(0, v) for v in unit_rem.values())
        if pos_unit_need != rem_total:
            return False
        if strict_diff:
            pos_diff_need = sum(max(0, v) for v in diff_rem.values())
            if pos_diff_need != rem_total:
                return False
        else:
            pos_diff_need = sum(max(0, v) for v in diff_rem.values())
            if pos_diff_need > rem_total + diff_tol * 3:
                return False

        # Every unit with positive remaining marks must be formable by remaining slots
        rem_slots = slots[slot_idx:]
        min_rem_slot = min(rem_slots) if rem_slots else 0
        for u, need in unit_rem.items():
            if need < 0:
                return False
            if 0 < need < min_rem_slot:
                return False
        for d, need in diff_rem.items():
            if need < -diff_tol:
                return False
            if strict_diff and 0 < need < min_rem_slot:
                return False

        # Check remaining question type minimums can fit in remaining slots
        if strict_qt and qtype_targets:
            qt_deficit = sum(max(0, tgt - qt_counts.get(qt, 0)) for qt, tgt in qtype_targets.items())
            if qt_deficit > len(rem_slots):
                return False

        # Check remaining CO count fits in remaining slots
        if req_los:
            missing_los = sum(1 for lo in req_los if lo_counts.get(lo, 0) == 0)
            # We only hard-prune COs if impossible with remaining slots
            if missing_los > len(rem_slots):
                return False

        return True

    def backtrack(slot_idx: int, enforce_los: bool) -> Optional[List[Dict[str, Any]]]:
        nonlocal nodes, best_partial, best_partial_score
        nodes += 1

        if slot_idx == n_slots:
            if any(v != 0 for v in unit_rem.values()):
                return None
            if strict_diff and any(v != 0 for v in diff_rem.values()):
                return None
            if strict_qt and any(qt_counts.get(qt, 0) < tgt for qt, tgt in qtype_targets.items()):
                return None
            if enforce_los and req_los and any(lo_counts.get(lo, 0) == 0 for lo in req_los):
                return None
            return list(selected)

        if nodes > 45000 or (time.monotonic() - start) > time_limit_sec:
            return None

        m = slots[slot_idx]
        pool = by_marks.get(m, [])

        # Dynamic heuristic ranking for this slot
        scored_cands = []
        for q in pool:
            qid = int(q["id"])
            if qid in selected_ids:
                continue
            u = int(q["unit"])
            d = str(q["difficulty"])
            if unit_rem.get(u, 0) < m:
                continue
            if strict_diff and diff_rem.get(d, 0) < m:
                continue
            if not strict_diff and diff_rem.get(d, 0) - m < -diff_tol:
                continue

            # Heuristic priority: AI score + needed CO + needed QType + topic diversity
            h = scores.get(qid, 50.0)
            if q.get("learning_outcome") in req_los and lo_counts.get(q["learning_outcome"], 0) == 0:
                h += 28.0
            qt = q.get("question_type", "")
            if qtype_targets.get(qt, 0) > qt_counts.get(qt, 0):
                h += 22.0
            if selected_topics.get(q.get("topic", ""), 0) > 0:
                h -= 18.0
            # Slight preference to fill tighter units first
            h += unit_rem.get(u, 0) * 0.4
            h += rng.uniform(-3.0, 3.0)
            scored_cands.append((h, q))

        scored_cands.sort(key=lambda x: x[0], reverse=True)

        for _, q in scored_cands:
            if nodes > 45000 or (time.monotonic() - start) > time_limit_sec:
                return None
            # Check text/semantic duplicate constraint
            if not allow_near_dups:
                too_sim, _ = is_too_similar_to_any(
                    q["text"], selected_texts, threshold=sim_threshold
                )
                if too_sim:
                    continue

            qid = int(q["id"])
            u = int(q["unit"])
            d = str(q["difficulty"])
            lo = str(q.get("learning_outcome", ""))
            qt = str(q.get("question_type", ""))
            topic = str(q.get("topic", ""))

            selected.append(q)
            selected_ids.add(qid)
            selected_texts.append(q["text"])
            unit_rem[u] -= m
            diff_rem[d] = diff_rem.get(d, 0) - m
            lo_counts[lo] += 1
            qt_counts[qt] += 1
            selected_topics[topic] += 1

            # Track best partial solution in case full constraint solving fails
            partial_score = sum(q2["marks"] for q2 in selected) * 2.0 + len(
                [l for l in req_los if lo_counts.get(l, 0) > 0]
            ) * 5.0
            if partial_score > best_partial_score:
                best_partial_score = partial_score
                best_partial = list(selected)

            if can_still_satisfy(slot_idx + 1):
                res = backtrack(slot_idx + 1, enforce_los)
                if res is not None:
                    return res

            selected.pop()
            selected_ids.remove(qid)
            selected_texts.pop()
            unit_rem[u] += m
            diff_rem[d] = diff_rem.get(d, 0) + m
            lo_counts[lo] -= 1
            qt_counts[qt] -= 1
            selected_topics[topic] -= 1

        return None

    # Pass 1: Enforce ALL constraints including full LO coverage
    ans = backtrack(0, enforce_los=True)
    if ans is not None:
        return ans, True, nodes

    # Pass 2: Try without hard LO pruning (allows warning if CO unavailable in exact mark combo)
    if req_los:
        start = time.monotonic()
        ans = backtrack(0, enforce_los=False)
        if ans is not None:
            return ans, True, nodes

    return (best_partial if best_partial else None), False, nodes


def _sort_paper_questions(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Orders questions into Section A (2M), Section B (5M), Section C (10M), then by Unit."""
    return sorted(questions, key=lambda q: (int(q.get("marks", 0)), int(q.get("unit", 0)), q.get("question_code", "")))


def _greedy_best_effort(
    candidates: List[Dict[str, Any]],
    scores: Dict[int, float],
    blueprint: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Used strictly to show an honest invalid draft report when quotas cannot be satisfied."""
    unit_targets = {int(k): int(v) for k, v in (blueprint.get("unit_marks") or {}).items()}
    marks_targets = {int(k): int(v) for k, v in (blueprint.get("marks_distribution") or {}).items() if int(v) > 0}
    sim_threshold = float(blueprint.get("similarity_threshold", 0.78))

    slots = []
    for m in sorted(marks_targets.keys(), reverse=True):
        slots.extend([m] * marks_targets[m])

    unit_rem = dict(unit_targets)
    selected = []
    used_ids = set()
    used_texts = []

    for m in slots:
        pool = [
            q for q in candidates
            if int(q["marks"]) == m and int(q["id"]) not in used_ids
        ]
        pool.sort(
            key=lambda q: (unit_rem.get(int(q["unit"]), 0) >= m, scores.get(int(q["id"]), 0)),
            reverse=True,
        )
        picked = None
        for q in pool:
            too_sim, _ = is_too_similar_to_any(q["text"], used_texts, threshold=sim_threshold)
            if not too_sim:
                picked = q
                break
        if picked:
            selected.append(picked)
            used_ids.add(int(picked["id"]))
            used_texts.append(picked["text"])
            unit_rem[int(picked["unit"])] = unit_rem.get(int(picked["unit"]), 0) - m
    return _sort_paper_questions(selected)


def generate_balanced_paper(
    bank: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
    ai_focus: str = "",
    use_live_ai: bool = True,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Full workflow orchestrator:
      1. Retrieve suitable questions from the bank (subject & unit filtered)
      2. Feasibility pre-check
      3. AI-assisted scoring & ranking
      4. CSP backtracking selection (with zero duplicates)
      5. Deterministic Quota Validation
      6. Conflict detection & automatic re-solve / replacement loop
      7. Final validation report (NEVER claims an invalid paper is valid!)
    """
    rng = random.Random(seed if seed is not None else int(time.time() * 1000) % 1000000)
    trace: List[Dict[str, Any]] = []

    target_subject = (blueprint.get("subject") or "").strip().lower()
    num_units = int(blueprint.get("num_units", 5))
    unit_targets = {int(k): int(v) for k, v in (blueprint.get("unit_marks") or {}).items()}
    allowed_units = set(unit_targets.keys()) if unit_targets else set(range(1, num_units + 1))

    # Step 1: Retrieve eligible questions
    subject_pool = [
        q for q in bank
        if not target_subject or q.get("subject", "").strip().lower() == target_subject
    ]
    eligible = [q for q in subject_pool if int(q.get("unit", 0)) in allowed_units]
    trace.append(
        {
            "step": 1,
            "stage": "Retrieve Suitable Questions",
            "status": "pass" if eligible else "fail",
            "message": f"Retrieved {len(eligible)} eligible question(s) from '{blueprint.get('subject')}' across units {sorted(allowed_units)}.",
        }
    )

    # Step 2: Feasibility Pre-check
    feasibility = check_bank_feasibility(eligible, blueprint)
    trace.append(
        {
            "step": 2,
            "stage": "Feasibility Pre-Check",
            "status": "pass" if feasibility["feasible"] else "fail",
            "message": (
                f"Pool holds {feasibility['bank_total_marks']} marks — sufficient to attempt {blueprint.get('total_marks')}M blueprint."
                if feasibility["feasible"]
                else feasibility["issues"][0]
            ),
        }
    )

    # Step 3: AI-Assisted Question Selection Scoring
    scores, ai_mode, ai_note = rank_questions_with_ai(
        eligible, blueprint, ai_focus=ai_focus, use_live_ai=use_live_ai
    )
    trace.append(
        {
            "step": 3,
            "stage": "AI-Assisted Question Ranking",
            "status": "pass",
            "message": f"Scored {len(eligible)} candidate(s) using {ai_mode}. {ai_note}",
        }
    )

    # Step 4 & 5: Backtracking Selection + Automatic Conflict Resolution Loop
    strict_diff = bool(blueprint.get("strict_difficulty", True))
    strict_qt = bool(blueprint.get("strict_question_types", False))

    selected: Optional[List[Dict[str, Any]]] = None
    validation: Optional[Dict[str, Any]] = None
    total_nodes = 0

    # Attempt 1: Strict requested constraints (also try meeting preferred question types for 100% score)
    if feasibility["feasible"]:
        qtype_targets = blueprint.get("question_type_distribution") or {}
        has_qtype_prefs = any(int(v) > 0 for v in qtype_targets.values())
        cand_sel, exact_ok, nodes = None, False, 0

        if has_qtype_prefs and not strict_qt:
            cand_sel, exact_ok, nodes = _solve_exact_paper(
                eligible, scores, blueprint, rng,
                time_limit_sec=3.5, strict_diff=strict_diff, strict_qt=True,
            )
            total_nodes += nodes

        if not (cand_sel and exact_ok):
            cand_sel, exact_ok, nodes = _solve_exact_paper(
                eligible, scores, blueprint, rng,
                time_limit_sec=2.5, strict_diff=strict_diff, strict_qt=strict_qt,
            )
            total_nodes += nodes
        if cand_sel and exact_ok:
            selected = _sort_paper_questions(cand_sel)
            validation = validate_paper_against_blueprint(selected, blueprint, available_bank=eligible)
            trace.append(
                {
                    "step": 4,
                    "stage": "Constraint-Satisfaction Selection",
                    "status": "pass",
                    "message": f"Selected {len(selected)} unique questions exploring {nodes} search states with zero duplicate conflicts.",
                }
            )
        else:
            # Attempt 2: Retry with alternative randomized ranking seed (conflict replacement loop)
            trace.append(
                {
                    "step": 4,
                    "stage": "Conflict Resolution & Replacement",
                    "status": "warning",
                    "message": "Initial assignment hit a quota conflict; re-running selection with shuffled conflict-free candidates...",
                }
            )
            for attempt in range(2):
                alt_rng = random.Random(rng.randint(1, 999999))
                cand_sel, exact_ok, nodes = _solve_exact_paper(
                    eligible, scores, blueprint, alt_rng,
                    time_limit_sec=2.0, strict_diff=strict_diff, strict_qt=strict_qt,
                )
                total_nodes += nodes
                if cand_sel and exact_ok:
                    selected = _sort_paper_questions(cand_sel)
                    validation = validate_paper_against_blueprint(selected, blueprint, available_bank=eligible)
                    trace.append(
                        {
                            "step": 5,
                            "stage": "Re-Validation After Auto-Replacement",
                            "status": "pass" if validation["is_valid"] else "fail",
                            "message": f"Conflict resolved on replacement attempt {attempt + 1}! Explored {total_nodes} states total.",
                        }
                    )
                    break

    # If still no exact solution, build honest best-effort draft so teacher sees exact red conflicts
    if selected is None or validation is None:
        draft = _greedy_best_effort(eligible, scores, blueprint)
        validation = validate_paper_against_blueprint(draft, blueprint, available_bank=eligible)

        # Merge feasibility issues so exact bank shortages appear prominently
        merged_conflicts = list(dict.fromkeys(feasibility["issues"] + validation["conflicts"]))
        merged_suggestions = list(dict.fromkeys(feasibility["suggestions"] + validation["suggestions"]))
        validation["conflicts"] = merged_conflicts
        validation["suggestions"] = merged_suggestions
        validation["overall_status"] = "invalid"
        validation["is_valid"] = False
        validation["overall_color"] = "red"
        if merged_conflicts:
            validation["summary"] = f"Paper generation failed: {merged_conflicts[0]}"
        selected = draft
        trace.append(
            {
                "step": 4,
                "stage": "Deterministic Quota Validation",
                "status": "fail",
                "message": validation["summary"],
            }
        )
    else:
        trace.append(
            {
                "step": len(trace) + 1,
                "stage": "Deterministic Quota Validation",
                "status": "pass" if validation["overall_status"] == "valid" else (
                    "warning" if validation["overall_status"] == "warning" else "fail"
                ),
                "message": validation["summary"],
            }
        )

    # Enrich each selected question snapshot with section label and AI relevance score
    section_map = {2: "A", 5: "B", 10: "C"}
    enriched_questions = []
    for idx, q in enumerate(selected, start=1):
        m = int(q["marks"])
        enriched_questions.append(
            {
                "order": idx,
                "section": section_map.get(m, "B"),
                "id": q["id"],
                "question_code": q["question_code"],
                "text": q["text"],
                "subject": q["subject"],
                "unit": int(q["unit"]),
                "topic": q["topic"],
                "marks": m,
                "difficulty": q["difficulty"],
                "question_type": q["question_type"],
                "learning_outcome": q["learning_outcome"],
                "tags": q.get("tags") or [],
                "ai_score": scores.get(int(q["id"]), 75.0),
            }
        )

    return {
        "questions": enriched_questions,
        "validation_report": validation,
        "generation_trace": trace,
        "feasibility": feasibility,
        "ai_mode": ai_mode,
        "ai_note": ai_note,
        "nodes_explored": total_nodes,
    }


def find_replacement_candidates(
    bank: List[Dict[str, Any]],
    current_questions: List[Dict[str, Any]],
    old_question_id: int,
    blueprint: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Finds eligible replacement questions for `old_question_id` and scores whether
    each keeps all blueprint quotas green.
    """
    old_q = next((q for q in current_questions if int(q.get("id", -1)) == int(old_question_id)), None)
    if not old_q:
        return []

    others = [q for q in current_questions if int(q.get("id", -1)) != int(old_question_id)]
    used_ids = {int(q["id"]) for q in current_questions if q.get("id") is not None}
    other_texts = [q["text"] for q in others]
    target_subject = (blueprint.get("subject") or old_q.get("subject") or "").strip().lower()
    sim_threshold = float(blueprint.get("similarity_threshold", 0.78))

    ranked = []
    for cand in bank:
        cid = int(cand["id"])
        if cid in used_ids:
            continue
        if target_subject and cand.get("subject", "").strip().lower() != target_subject:
            continue
        # Prioritize same marks & same unit for quota preservation
        too_sim, sim_val = is_too_similar_to_any(cand["text"], other_texts, threshold=sim_threshold)
        if too_sim:
            continue

        same_marks = int(cand["marks"]) == int(old_q["marks"])
        same_unit = int(cand["unit"]) == int(old_q["unit"])
        same_diff = cand["difficulty"] == old_q["difficulty"]

        # Simulate replacing and run deterministic quota check
        trial = others + [cand]
        rep = validate_paper_against_blueprint(trial, blueprint)

        ranked.append(
            {
                "id": cid,
                "question_code": cand["question_code"],
                "text": cand["text"],
                "unit": int(cand["unit"]),
                "topic": cand["topic"],
                "marks": int(cand["marks"]),
                "difficulty": cand["difficulty"],
                "question_type": cand["question_type"],
                "learning_outcome": cand["learning_outcome"],
                "tags": cand.get("tags") or [],
                "same_marks": same_marks,
                "same_unit": same_unit,
                "same_difficulty": same_diff,
                "keeps_valid": rep["is_valid"],
                "resulting_status": rep["overall_status"],
                "resulting_compliance": rep["compliance_score"],
                "max_similarity_pct": round(sim_val * 100, 1),
            }
        )

    ranked.sort(
        key=lambda r: (
            r["keeps_valid"],
            r["resulting_compliance"],
            r["same_marks"],
            r["same_unit"],
            r["same_difficulty"],
            -r["max_similarity_pct"],
        ),
        reverse=True,
    )
    return ranked[:20]
