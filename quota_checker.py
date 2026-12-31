from collections import Counter, defaultdict
from typing import List, Dict, Any, Optional

from duplicate_detector import detect_duplicates_in_list


def _status_priority(status: str) -> int:
    return {"pass": 0, "warning": 1, "fail": 2}.get(status, 2)


def validate_paper_against_blueprint(
    questions: List[Dict[str, Any]],
    blueprint: Dict[str, Any],
    available_bank: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Deterministic Rule-Based Quota Validation Engine.
    Never claims an invalid paper is valid.
    Returns Green ('pass'), Yellow ('warning'), or Red ('fail') for every rule
    plus detailed conflicts and actionable solutions.
    """
    target_total = int(blueprint.get("total_marks", 50))
    unit_targets: Dict[int, int] = {
        int(k): int(v) for k, v in (blueprint.get("unit_marks") or {}).items()
    }
    diff_targets: Dict[str, int] = {
        str(k): int(v) for k, v in (blueprint.get("difficulty_distribution") or {}).items()
    }
    marks_targets: Dict[int, int] = {
        int(k): int(v) for k, v in (blueprint.get("marks_distribution") or {}).items() if int(v) > 0
    }
    qtype_targets: Dict[str, int] = {
        str(k): int(v) for k, v in (blueprint.get("question_type_distribution") or {}).items() if int(v) > 0
    }
    required_los: List[str] = [
        str(lo).strip() for lo in (blueprint.get("required_learning_outcomes") or []) if str(lo).strip()
    ]
    strict_difficulty = bool(blueprint.get("strict_difficulty", True))
    strict_qtypes = bool(blueprint.get("strict_question_types", False))
    allow_near_dups = bool(blueprint.get("allow_near_duplicates", False))
    sim_threshold = float(blueprint.get("similarity_threshold", 0.78))

    # Actual aggregations
    actual_total = sum(int(q.get("marks", 0)) for q in questions)
    unit_actual: Dict[int, int] = defaultdict(int)
    diff_actual: Dict[str, int] = defaultdict(int)
    marks_actual: Dict[int, int] = defaultdict(int)
    qtype_actual: Dict[str, int] = defaultdict(int)
    lo_actual: Dict[str, int] = defaultdict(int)
    lo_counts: Dict[str, int] = defaultdict(int)

    for q in questions:
        m = int(q.get("marks", 0))
        unit_actual[int(q.get("unit", 0))] += m
        diff_actual[str(q.get("difficulty", ""))] += m
        marks_actual[m] += 1
        qtype_actual[str(q.get("question_type", ""))] += 1
        lo = str(q.get("learning_outcome", "")).strip()
        if lo:
            lo_actual[lo] += m
            lo_counts[lo] += 1

    # Duplicate check (by ID and by semantic/text similarity)
    id_counts = Counter(q.get("id") for q in questions if q.get("id") is not None)
    repeated_ids = [qid for qid, c in id_counts.items() if c > 1]
    dup_scan = detect_duplicates_in_list(questions, threshold=sim_threshold)
    exact_pairs = [p for p in dup_scan["pairs"] if p["match_type"] == "exact"]
    near_pairs = [p for p in dup_scan["pairs"] if p["match_type"] == "near"]

    checks: List[Dict[str, Any]] = []
    conflicts: List[str] = []
    suggestions: List[str] = []

    # Helper to compute available marks in bank for better error messages
    def bank_unit_marks(u: int) -> int:
        if not available_bank:
            return 0
        return sum(int(b.get("marks", 0)) for b in available_bank if int(b.get("unit", 0)) == u)

    def bank_diff_marks(d: str) -> int:
        if not available_bank:
            return 0
        return sum(int(b.get("marks", 0)) for b in available_bank if str(b.get("difficulty", "")) == d)

    # 1. Total Marks Check
    total_status = "pass" if actual_total == target_total else "fail"
    total_diff = actual_total - target_total
    checks.append(
        {
            "id": "total_marks",
            "category": "Total Marks",
            "label": f"Total paper marks must equal {target_total}",
            "status": total_status,
            "expected": f"{target_total} marks",
            "actual": f"{actual_total} marks",
            "progress": round(min((actual_total / max(target_total, 1)) * 100, 100), 1),
            "message": (
                f"Exact match: {actual_total}/{target_total} marks."
                if total_status == "pass"
                else f"Mismatch of {abs(total_diff)} marks ({'over' if total_diff > 0 else 'short'} target)."
            ),
            "details": [],
        }
    )
    if total_status == "fail":
        conflicts.append(
            f"Total marks mismatch: Blueprint requires {target_total} marks, but selected paper totals {actual_total} marks."
        )
        suggestions.append(
            f"Add or remove questions totaling {abs(total_diff)} marks so the paper sums exactly to {target_total}."
        )

    # 2. Unit-wise Quota Check
    unit_details = []
    unit_failed = False
    for u in sorted(set(unit_targets.keys()) | set(unit_actual.keys())):
        exp = unit_targets.get(u, 0)
        act = unit_actual.get(u, 0)
        st = "pass" if act == exp else "fail"
        if st == "fail":
            unit_failed = True
            avail = bank_unit_marks(u)
            if available_bank is not None and avail < exp:
                conflicts.append(
                    f"Unit {u} requires {exp} marks, but only {avail} marks of eligible questions are available in the question bank."
                )
                suggestions.append(
                    f"Add at least {exp - avail} more marks of questions to Unit {u}, or reduce Unit {u}'s quota from {exp} to {avail} marks."
                )
            else:
                conflicts.append(
                    f"Unit {u} quota not satisfied: requires {exp} marks, got {act} marks."
                )
                suggestions.append(
                    f"Swap questions so Unit {u} contributes exactly {exp} marks."
                )
        unit_details.append(
            {
                "key": f"Unit {u}",
                "expected": exp,
                "actual": act,
                "unit": "marks",
                "status": st,
            }
        )
    unit_status = "fail" if unit_failed else "pass"
    unit_pass_count = sum(1 for d in unit_details if d["status"] == "pass")
    checks.append(
        {
            "id": "unit_quotas",
            "category": "Unit-wise Distribution",
            "label": "Marks allocation matches every unit quota",
            "status": unit_status,
            "expected": ", ".join(f"U{k}:{v}M" for k, v in sorted(unit_targets.items())),
            "actual": ", ".join(f"U{k}:{unit_actual.get(k, 0)}M" for k, v in sorted(unit_targets.items())),
            "progress": round((unit_pass_count / max(len(unit_details), 1)) * 100, 1),
            "message": (
                f"All {len(unit_details)} unit quotas satisfied exactly."
                if unit_status == "pass"
                else f"{len(unit_details) - unit_pass_count} unit(s) do not meet their required mark quota."
            ),
            "details": unit_details,
        }
    )

    # 3. Difficulty Distribution Check
    diff_details = []
    diff_status = "pass"
    for d_name in ["Easy", "Medium", "Hard"]:
        exp = diff_targets.get(d_name, 0)
        act = diff_actual.get(d_name, 0)
        if exp == 0 and act == 0:
            continue
        delta = abs(act - exp)
        if delta == 0:
            st = "pass"
        elif not strict_difficulty and delta <= 5:
            st = "warning"
            if diff_status == "pass":
                diff_status = "warning"
        else:
            st = "fail"
            diff_status = "fail"
            avail = bank_diff_marks(d_name)
            if available_bank is not None and avail < exp:
                conflicts.append(
                    f"Difficulty '{d_name}' requires {exp} marks, but only {avail} marks of eligible '{d_name}' questions exist."
                )
                suggestions.append(
                    f"Add more '{d_name}' questions ({exp - avail} marks deficit) or relax the difficulty distribution."
                )
            else:
                conflicts.append(
                    f"Difficulty '{d_name}' quota not satisfied: requires {exp} marks, got {act} marks."
                )
                suggestions.append(
                    f"Replace question(s) to shift {delta} marks {'into' if act < exp else 'out of'} '{d_name}' difficulty."
                )
        diff_details.append(
            {
                "key": d_name,
                "expected": exp,
                "actual": act,
                "unit": "marks",
                "status": st,
            }
        )
    diff_pass_ratio = (
        sum(1.0 if d["status"] == "pass" else (0.6 if d["status"] == "warning" else 0.0) for d in diff_details)
        / max(len(diff_details), 1)
    )
    checks.append(
        {
            "id": "difficulty_quotas",
            "category": "Difficulty Balance",
            "label": "Easy / Medium / Hard mark distribution",
            "status": diff_status,
            "expected": ", ".join(f"{k}:{v}M" for k, v in diff_targets.items()),
            "actual": ", ".join(f"{k}:{diff_actual.get(k, 0)}M" for k in diff_targets.keys()),
            "progress": round(diff_pass_ratio * 100, 1),
            "message": (
                "Difficulty quotas match blueprint targets exactly."
                if diff_status == "pass"
                else (
                    "Minor deviation within flexible tolerance (±5 marks)."
                    if diff_status == "warning"
                    else "Difficulty distribution does not satisfy blueprint quotas."
                )
            ),
            "details": diff_details,
        }
    )

    # 4. Marks-per-Question / Section Structure Check
    marks_details = []
    marks_failed = False
    for m in sorted(set(marks_targets.keys()) | set(marks_actual.keys())):
        exp = marks_targets.get(m, 0)
        act = marks_actual.get(m, 0)
        st = "pass" if act == exp else "fail"
        if st == "fail":
            marks_failed = True
            conflicts.append(
                f"Section structure mismatch for {m}-mark questions: requires {exp} question(s), got {act}."
            )
            suggestions.append(
                f"Ensure the paper includes exactly {exp} question(s) worth {m} marks each."
            )
        marks_details.append(
            {
                "key": f"{m}-Mark Questions",
                "expected": exp,
                "actual": act,
                "unit": "questions",
                "status": st,
            }
        )
    marks_status = "fail" if marks_failed else "pass"
    m_pass = sum(1 for d in marks_details if d["status"] == "pass")
    checks.append(
        {
            "id": "marks_structure",
            "category": "Marks & Section Structure",
            "label": "Counts of 2M / 5M / 10M questions match sections",
            "status": marks_status,
            "expected": ", ".join(f"{v}×{k}M" for k, v in sorted(marks_targets.items())),
            "actual": ", ".join(f"{marks_actual.get(k, 0)}×{k}M" for k in sorted(marks_targets.keys())),
            "progress": round((m_pass / max(len(marks_details), 1)) * 100, 1),
            "message": (
                "All section question counts match blueprint."
                if marks_status == "pass"
                else "Section question count(s) differ from blueprint."
            ),
            "details": marks_details,
        }
    )

    # 5. Question Type Distribution Check
    qtype_details = []
    qtype_status = "pass"
    if qtype_targets:
        for qt, exp in qtype_targets.items():
            act = qtype_actual.get(qt, 0)
            if act >= exp:
                st = "pass"
            elif not strict_qtypes:
                st = "warning"
                if qtype_status == "pass":
                    qtype_status = "warning"
                suggestions.append(
                    f"Consider replacing a question with '{qt}' to reach target ({act}/{exp})."
                )
            else:
                st = "fail"
                qtype_status = "fail"
                conflicts.append(
                    f"Question type '{qt}' requires at least {exp} question(s), but only {act} included."
                )
                suggestions.append(
                    f"Add or swap in {exp - act} more '{qt}' question(s), or disable strict question type enforcement."
                )
            qtype_details.append(
                {
                    "key": qt,
                    "expected": exp,
                    "actual": act,
                    "unit": "questions",
                    "status": st,
                }
            )
        qt_ratio = (
            sum(1.0 if d["status"] == "pass" else (0.6 if d["status"] == "warning" else 0.0) for d in qtype_details)
            / max(len(qtype_details), 1)
        )
        qt_msg = (
            "All required question types are satisfied."
            if qtype_status == "pass"
            else (
                "Some preferred question types have partial coverage (flexible mode)."
                if qtype_status == "warning"
                else "Required question type quotas are not met."
            )
        )
    else:
        qtype_status = "pass"
        qt_ratio = 1.0
        qt_msg = "No strict question type minimums specified (balanced mix used)."
        for qt, act in sorted(qtype_actual.items()):
            qtype_details.append(
                {"key": qt, "expected": 0, "actual": act, "unit": "questions", "status": "pass"}
            )
    checks.append(
        {
            "id": "question_types",
            "category": "Question Type Distribution",
            "label": "Question formats meet blueprint requirements",
            "status": qtype_status,
            "expected": (
                ", ".join(f"{k}≥{v}" for k, v in qtype_targets.items())
                if qtype_targets
                else "Any balanced mix"
            ),
            "actual": ", ".join(f"{k}:{v}" for k, v in sorted(qtype_actual.items())),
            "progress": round(qt_ratio * 100, 1),
            "message": qt_msg,
            "details": qtype_details,
        }
    )

    # 6. Duplicate Prevention Check
    has_exact_dup = bool(repeated_ids) or len(exact_pairs) > 0
    has_near_dup = len(near_pairs) > 0
    if has_exact_dup:
        dup_status = "fail"
        dup_msg = (
            f"Duplicate detected: {len(repeated_ids)} repeated ID(s), {len(exact_pairs)} exact text match(es)."
        )
        conflicts.append(
            f"Duplicate questions detected inside the paper ({len(repeated_ids) + len(exact_pairs)} exact duplicate conflict(s))."
        )
        suggestions.append("Replace duplicated question(s) with unique alternatives from the same unit and mark tier.")
        dup_progress = 0.0
    elif has_near_dup and not allow_near_dups:
        dup_status = "warning"
        dup_msg = (
            f"0 exact duplicates, but {len(near_pairs)} near-duplicate pair(s) exceed {int(sim_threshold*100)}% similarity."
        )
        suggestions.append("Consider replacing one question from each similar pair to maximize topic diversity.")
        dup_progress = 70.0
    else:
        dup_status = "pass"
        dup_msg = "Zero exact or near-duplicate questions found."
        dup_progress = 100.0

    checks.append(
        {
            "id": "duplicate_prevention",
            "category": "Duplicate Prevention",
            "label": "No duplicate or overly similar questions",
            "status": dup_status,
            "expected": "0 duplicates",
            "actual": f"{len(exact_pairs) + len(repeated_ids)} exact, {len(near_pairs)} near",
            "progress": dup_progress,
            "message": dup_msg,
            "details": [
                {
                    "key": f"{p['question_a']['question_code']} ↔ {p['question_b']['question_code']}",
                    "expected": f"<{int(sim_threshold*100)}% similarity",
                    "actual": f"{p['similarity']}% ({p['match_type']})",
                    "status": "fail" if p["match_type"] == "exact" else "warning",
                }
                for p in dup_scan["pairs"]
            ],
        }
    )

    # 7. Learning Outcome Coverage Check
    lo_details = []
    if required_los:
        covered = [lo for lo in required_los if lo_counts.get(lo, 0) > 0]
        missing = [lo for lo in required_los if lo_counts.get(lo, 0) == 0]
        lo_pct = round((len(covered) / max(len(required_los), 1)) * 100, 1)
        if not missing:
            lo_status = "pass"
            lo_msg = f"All {len(required_los)} required learning outcomes are covered."
        elif len(covered) >= max(1, len(required_los) - 1):
            lo_status = "warning"
            lo_msg = f"Partial coverage: {len(covered)}/{len(required_los)} outcomes covered. Missing: {', '.join(missing)}."
            suggestions.append(
                f"Swap a question with one tagged {', '.join(missing)} to achieve 100% learning outcome coverage."
            )
        else:
            lo_status = "fail"
            lo_msg = f"Missing required learning outcomes: {', '.join(missing)}."
            conflicts.append(
                f"Learning outcome coverage incomplete: missing {', '.join(missing)}."
            )
            suggestions.append(
                f"Add questions covering {', '.join(missing)} or adjust required outcomes in the blueprint."
            )
        for lo in required_los:
            lo_details.append(
                {
                    "key": lo,
                    "expected": 1,
                    "actual": lo_counts.get(lo, 0),
                    "unit": "questions",
                    "marks": lo_actual.get(lo, 0),
                    "status": "pass" if lo_counts.get(lo, 0) > 0 else lo_status,
                }
            )
    else:
        lo_status = "pass"
        lo_pct = 100.0
        lo_msg = f"{len(lo_counts)} learning outcome(s) covered across selected questions."
        for lo, cnt in sorted(lo_counts.items()):
            lo_details.append(
                {"key": lo, "expected": 0, "actual": cnt, "unit": "questions", "marks": lo_actual.get(lo, 0), "status": "pass"}
            )

    checks.append(
        {
            "id": "learning_outcomes",
            "category": "Learning Outcome Coverage",
            "label": "All required COs mapped and assessed",
            "status": lo_status,
            "expected": ", ".join(required_los) if required_los else "Any",
            "actual": ", ".join(sorted(lo_counts.keys())) if lo_counts else "None",
            "progress": lo_pct,
            "message": lo_msg,
            "details": lo_details,
        }
    )

    # Overall status & compliance score
    overall_priority = max((_status_priority(c["status"]) for c in checks), default=0)
    overall_status = {0: "valid", 1: "warning", 2: "invalid"}[overall_priority]
    overall_color = {"valid": "green", "warning": "yellow", "invalid": "red"}[overall_status]

    # Weighted compliance score
    weights = {
        "total_marks": 20,
        "unit_quotas": 20,
        "difficulty_quotas": 15,
        "marks_structure": 15,
        "question_types": 10,
        "duplicate_prevention": 10,
        "learning_outcomes": 10,
    }
    score = sum(weights.get(c["id"], 10) * (c["progress"] / 100.0) for c in checks)
    compliance_score = round(min(max(score, 0.0), 100.0), 1)

    # Deduplicate suggestions preserving order
    unique_suggestions = list(dict.fromkeys(suggestions))
    unique_conflicts = list(dict.fromkeys(conflicts))

    return {
        "overall_status": overall_status,  # valid | warning | invalid
        "is_valid": overall_status != "invalid",
        "overall_color": overall_color,  # green | yellow | red
        "compliance_score": compliance_score,
        "summary": (
            f"All deterministic quotas satisfied! Paper is valid ({actual_total}/{target_total} marks)."
            if overall_status == "valid"
            else (
                f"Paper meets core quotas with minor warnings ({actual_total}/{target_total} marks)."
                if overall_status == "warning"
                else f"Paper generation failed: {unique_conflicts[0] if unique_conflicts else 'Blueprint constraints not satisfied.'}"
            )
        ),
        "achieved_marks": actual_total,
        "target_marks": target_total,
        "total_questions": len(questions),
        "checks": checks,
        "conflicts": unique_conflicts,
        "suggestions": unique_suggestions,
        "breakdowns": {
            "unit_marks": {str(k): v for k, v in sorted(unit_actual.items())},
            "difficulty_marks": dict(diff_actual),
            "marks_counts": {str(k): v for k, v in sorted(marks_actual.items())},
            "question_type_counts": dict(qtype_actual),
            "learning_outcome_counts": dict(lo_counts),
            "learning_outcome_marks": dict(lo_actual),
        },
        "duplicate_scan": dup_scan,
    }
