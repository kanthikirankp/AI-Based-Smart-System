import io
import os
import re
from contextlib import asynccontextmanager
from collections import Counter, defaultdict
from typing import List, Dict, Any, Optional

import pandas as pd
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Query,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database import Base, engine, get_db, SessionLocal
from models import Teacher, Question, Blueprint, GeneratedPaper
from schemas import (
    TeacherRegister,
    TeacherLogin,
    TeacherOut,
    AuthResponse,
    QuestionCreate,
    QuestionUpdate,
    QuestionOut,
    BlueprintCreate,
    BlueprintUpdate,
    BlueprintOut,
    GeneratePaperRequest,
    ReplaceQuestionRequest,
    EditPaperQuestionRequest,
    UpdatePaperMetaRequest,
    ValidateCustomRequest,
    GeneratedPaperOut,
)
from auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_teacher,
)
from duplicate_detector import detect_duplicates_in_list
from quota_checker import validate_paper_against_blueprint
from paper_generator import (
    check_bank_feasibility,
    generate_balanced_paper,
    find_replacement_candidates,
    _sort_paper_questions,
)
from exporters import generate_pdf_bytes, generate_docx_bytes
from seed_data import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Smart Question Paper Balancer API",
    description="AI-Powered Exam Paper Generator with Deterministic Quota Validation",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _q_to_dict(q: Question) -> Dict[str, Any]:
    return {
        "id": q.id,
        "question_code": q.question_code,
        "text": q.text,
        "subject": q.subject,
        "unit": q.unit,
        "topic": q.topic,
        "marks": q.marks,
        "difficulty": q.difficulty,
        "question_type": q.question_type,
        "learning_outcome": q.learning_outcome,
        "tags": q.tags or [],
    }


def _bp_to_dict(bp: Blueprint) -> Dict[str, Any]:
    return {
        "id": bp.id,
        "name": bp.name,
        "college_name": bp.college_name,
        "department": bp.department,
        "subject": bp.subject,
        "subject_code": bp.subject_code,
        "exam_duration": bp.exam_duration,
        "total_marks": bp.total_marks,
        "num_units": bp.num_units,
        "unit_marks": bp.unit_marks or {},
        "difficulty_distribution": bp.difficulty_distribution or {},
        "marks_distribution": bp.marks_distribution or {},
        "question_type_distribution": bp.question_type_distribution or {},
        "required_learning_outcomes": bp.required_learning_outcomes or [],
        "strict_difficulty": bp.strict_difficulty,
        "strict_question_types": bp.strict_question_types,
        "allow_near_duplicates": bp.allow_near_duplicates,
        "similarity_threshold": bp.similarity_threshold,
        "instructions": bp.instructions or [],
        "description": bp.description or "",
    }


def _next_question_code(db: Session, subject: str, unit: int) -> str:
    prefix = re.sub(r"[^A-Za-z]", "", subject).upper()[:4] or "QUES"
    existing = db.query(Question.question_code).all()
    nums = []
    for (code,) in existing:
        m = re.search(r"(\d+)$", code or "")
        if m:
            nums.append(int(m.group(1)))
    nxt = (max(nums) + 1) if nums else 1
    candidate = f"{prefix}-U{unit}-{nxt:03d}"
    while db.query(Question).filter(Question.question_code == candidate).first():
        nxt += 1
        candidate = f"{prefix}-U{unit}-{nxt:03d}"
    return candidate


def _normalize_difficulty(val: str) -> str:
    v = (val or "").strip().lower()
    if v in ("easy", "e", "basic", "low"):
        return "Easy"
    if v in ("medium", "med", "m", "moderate", "intermediate"):
        return "Medium"
    if v in ("hard", "h", "difficult", "advanced", "high"):
        return "Hard"
    return "Medium"


# ======================== HEALTH ========================
@app.get("/api/health")
def health_check():
    ai_provider = (
        "gemini"
        if os.getenv("GEMINI_API_KEY", "").strip()
        else ("openai" if os.getenv("OPENAI_API_KEY", "").strip() else "local")
    )
    return {"status": "ok", "service": "Smart Question Paper Balancer", "ai_provider": ai_provider}


# ======================== AUTH ========================
@app.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_teacher(payload: TeacherRegister, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(Teacher).filter(Teacher.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists.",
        )
    teacher = Teacher(
        full_name=payload.full_name.strip(),
        email=email,
        department=payload.department.strip() or "Computer Science & AI-ML",
        institution=payload.institution.strip() or "National Institute of Engineering & Technology",
        password_hash=hash_password(payload.password),
    )
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    token = create_access_token(teacher.id, teacher.email)
    return AuthResponse(access_token=token, teacher=TeacherOut.model_validate(teacher))


@app.post("/api/auth/login", response_model=AuthResponse)
def login_teacher(payload: TeacherLogin, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    teacher = db.query(Teacher).filter(Teacher.email == email).first()
    if not teacher or not verify_password(payload.password, teacher.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = create_access_token(teacher.id, teacher.email)
    return AuthResponse(access_token=token, teacher=TeacherOut.model_validate(teacher))


@app.get("/api/auth/me", response_model=TeacherOut)
def get_me(current_teacher: Teacher = Depends(get_current_teacher)):
    return TeacherOut.model_validate(current_teacher)


# ======================== DASHBOARD & ANALYTICS ========================
@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    questions = db.query(Question).all()
    q_dicts = [_q_to_dict(q) for q in questions]
    blueprints = db.query(Blueprint).all()
    papers = db.query(GeneratedPaper).order_by(GeneratedPaper.created_at.desc()).all()

    total_questions = len(q_dicts)
    units_available = sorted({int(q["unit"]) for q in q_dicts})
    total_marks = sum(int(q["marks"]) for q in q_dicts)
    subjects = sorted({q["subject"] for q in q_dicts})

    dup_report = detect_duplicates_in_list(q_dicts, threshold=0.78)

    # Active blueprint quota validation summary (latest non-conflict blueprint)
    active_bp = next(
        (bp for bp in blueprints if "Conflict" not in bp.name),
        blueprints[0] if blueprints else None,
    )
    active_feasibility = None
    if active_bp:
        bp_dict = _bp_to_dict(active_bp)
        pool = [
            q for q in q_dicts
            if q["subject"].strip().lower() == bp_dict["subject"].strip().lower()
        ]
        active_feasibility = check_bank_feasibility(pool, bp_dict)

    # Distributions
    unit_marks = defaultdict(int)
    unit_counts = defaultdict(int)
    diff_counts = Counter()
    diff_marks = defaultdict(int)
    marks_counts = Counter()
    qtype_counts = Counter()
    lo_counts = Counter()
    lo_marks = defaultdict(int)

    for q in q_dicts:
        unit_marks[q["unit"]] += q["marks"]
        unit_counts[q["unit"]] += 1
        diff_counts[q["difficulty"]] += 1
        diff_marks[q["difficulty"]] += q["marks"]
        marks_counts[q["marks"]] += 1
        qtype_counts[q["question_type"]] += 1
        lo_counts[q["learning_outcome"]] += 1
        lo_marks[q["learning_outcome"]] += q["marks"]

    valid_papers = sum(1 for p in papers if p.status == "valid")
    avg_compliance = (
        round(sum(p.compliance_score for p in papers) / len(papers), 1)
        if papers
        else 0.0
    )

    ai_provider = (
        "Gemini LLM API"
        if os.getenv("GEMINI_API_KEY", "").strip()
        else ("OpenAI LLM API" if os.getenv("OPENAI_API_KEY", "").strip() else "Smart Local Engine")
    )

    return {
        "kpis": {
            "total_questions": total_questions,
            "total_units": len(units_available),
            "total_marks": total_marks,
            "generated_papers": len(papers),
            "valid_papers": valid_papers,
            "duplicate_pairs": dup_report["duplicate_pair_count"],
            "affected_duplicate_questions": len(dup_report["affected_question_ids"]),
            "avg_compliance": avg_compliance,
            "quota_status": active_feasibility["status"] if active_feasibility else "yellow",
            "quota_label": (
                "All Quotas Satisfied"
                if active_feasibility and active_feasibility["status"] == "green"
                else (
                    "Warnings Present"
                    if active_feasibility and active_feasibility["status"] == "yellow"
                    else "Quota Conflict Detected"
                )
            ),
            "active_blueprint_name": active_bp.name if active_bp else None,
            "ai_provider": ai_provider,
        },
        "subjects": subjects,
        "units_available": units_available,
        "charts": {
            "unit_distribution": [
                {"unit": f"Unit {u}", "unit_num": u, "questions": unit_counts[u], "marks": unit_marks[u]}
                for u in sorted(unit_counts.keys())
            ],
            "difficulty_distribution": [
                {"name": d, "questions": diff_counts.get(d, 0), "marks": diff_marks.get(d, 0)}
                for d in ["Easy", "Medium", "Hard"]
            ],
            "marks_distribution": [
                {"name": f"{m} Marks", "marks": m, "questions": marks_counts.get(m, 0), "total_marks": m * marks_counts.get(m, 0)}
                for m in sorted(marks_counts.keys())
            ],
            "question_type_distribution": [
                {"name": qt, "questions": cnt} for qt, cnt in qtype_counts.most_common()
            ],
            "learning_outcome_distribution": [
                {"outcome": lo, "questions": lo_counts[lo], "marks": lo_marks[lo]}
                for lo in sorted(lo_counts.keys())
            ],
        },
        "recent_papers": [
            {
                "id": p.id,
                "title": p.title,
                "subject": p.subject,
                "total_marks": p.total_marks,
                "achieved_marks": p.achieved_marks,
                "compliance_score": p.compliance_score,
                "status": p.status,
                "question_count": len(p.questions_data or []),
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in papers[:6]
        ],
        "duplicate_summary": {
            "pair_count": dup_report["duplicate_pair_count"],
            "exact_count": dup_report["exact_count"],
            "near_count": dup_report["near_count"],
            "top_pairs": dup_report["pairs"][:5],
        },
    }


@app.get("/api/analytics/report")
def get_analytics_report(
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    summary = get_dashboard_summary(db=db, current_teacher=current_teacher)
    q_dicts = [_q_to_dict(q) for q in db.query(Question).all()]
    dup_full = detect_duplicates_in_list(q_dicts, threshold=0.75)
    blueprints = db.query(Blueprint).all()
    papers = db.query(GeneratedPaper).order_by(GeneratedPaper.created_at.desc()).all()

    bp_feasibilities = []
    for bp in blueprints:
        bpd = _bp_to_dict(bp)
        pool = [q for q in q_dicts if q["subject"].strip().lower() == bpd["subject"].strip().lower()]
        f = check_bank_feasibility(pool, bpd)
        bp_feasibilities.append(
            {
                "id": bp.id,
                "name": bp.name,
                "total_marks": bp.total_marks,
                "feasible": f["feasible"],
                "status": f["status"],
                "issues": f["issues"],
                "warnings": f["warnings"],
            }
        )

    paper_compliance = [
        {
            "id": p.id,
            "title": p.title,
            "compliance_score": p.compliance_score,
            "status": p.status,
            "achieved_marks": p.achieved_marks,
            "total_marks": p.total_marks,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in papers
    ]

    return {
        **summary,
        "duplicate_report": dup_full,
        "blueprint_feasibility": bp_feasibilities,
        "paper_compliance": paper_compliance,
    }


# ======================== QUESTION BANK ========================
@app.get("/api/questions", response_model=List[QuestionOut])
def list_questions(
    search: Optional[str] = None,
    subject: Optional[str] = None,
    unit: Optional[int] = None,
    marks: Optional[int] = None,
    difficulty: Optional[str] = None,
    question_type: Optional[str] = None,
    learning_outcome: Optional[str] = None,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    query = db.query(Question)
    if subject:
        query = query.filter(Question.subject == subject)
    if unit is not None:
        query = query.filter(Question.unit == unit)
    if marks is not None:
        query = query.filter(Question.marks == marks)
    if difficulty:
        query = query.filter(Question.difficulty == difficulty)
    if question_type:
        query = query.filter(Question.question_type == question_type)
    if learning_outcome:
        query = query.filter(Question.learning_outcome == learning_outcome)

    rows = query.order_by(Question.unit.asc(), Question.marks.asc(), Question.id.asc()).all()
    if search:
        s = search.strip().lower()
        rows = [
            q for q in rows
            if s in q.text.lower()
            or s in q.topic.lower()
            or s in q.question_code.lower()
            or s in q.subject.lower()
            or any(s in str(t).lower() for t in (q.tags or []))
        ]
    return [QuestionOut.model_validate(q) for q in rows]


@app.post("/api/questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(
    payload: QuestionCreate,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    if payload.marks not in (2, 5, 10):
        raise HTTPException(
            status_code=400,
            detail="Marks must be 2, 5, or 10.",
        )
    diff = _normalize_difficulty(payload.difficulty)
    code = payload.question_code.strip() if payload.question_code else _next_question_code(db, payload.subject, payload.unit)
    if db.query(Question).filter(Question.question_code == code).first():
        raise HTTPException(status_code=400, detail=f"Question code '{code}' already exists.")

    q = Question(
        question_code=code,
        text=payload.text.strip(),
        subject=payload.subject.strip(),
        unit=payload.unit,
        topic=payload.topic.strip(),
        marks=payload.marks,
        difficulty=diff,
        question_type=payload.question_type.strip(),
        learning_outcome=payload.learning_outcome.strip().upper(),
        tags=[t.strip() for t in (payload.tags or []) if str(t).strip()],
    )
    db.add(q)
    db.commit()
    db.refresh(q)
    return QuestionOut.model_validate(q)


@app.put("/api/questions/{question_id}", response_model=QuestionOut)
def update_question(
    question_id: int,
    payload: QuestionUpdate,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    q = db.query(Question).filter(Question.id == question_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Question not found.")

    data = payload.model_dump(exclude_unset=True)
    if "marks" in data and data["marks"] not in (2, 5, 10):
        raise HTTPException(status_code=400, detail="Marks must be 2, 5, or 10.")
    if "difficulty" in data and data["difficulty"] is not None:
        data["difficulty"] = _normalize_difficulty(data["difficulty"])
    if "learning_outcome" in data and data["learning_outcome"] is not None:
        data["learning_outcome"] = data["learning_outcome"].strip().upper()
    if "question_code" in data and data["question_code"]:
        existing = db.query(Question).filter(
            Question.question_code == data["question_code"], Question.id != question_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Another question already uses this code.")

    for key, val in data.items():
        setattr(q, key, val)
    db.commit()
    db.refresh(q)
    return QuestionOut.model_validate(q)


@app.delete("/api/questions/{question_id}")
def delete_question(
    question_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    q = db.query(Question).filter(Question.id == question_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Question not found.")
    db.delete(q)
    db.commit()
    return {"deleted": True, "id": question_id}


@app.get("/api/questions/duplicates")
def scan_duplicates(
    threshold: float = Query(default=0.75, ge=0.5, le=1.0),
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    q_dicts = [_q_to_dict(q) for q in db.query(Question).all()]
    return detect_duplicates_in_list(q_dicts, threshold=threshold)


@app.get("/api/questions/template")
def download_csv_template():
    df = pd.DataFrame(
        [
            {
                "question_code": "AIML-U1-101",
                "text": "Explain how heuristic search differs from uninformed search with an example.",
                "subject": "Artificial Intelligence & Machine Learning",
                "unit": 1,
                "topic": "Informed Search",
                "marks": 5,
                "difficulty": "Medium",
                "question_type": "Descriptive",
                "learning_outcome": "CO1",
                "tags": "search,heuristic,AI",
            },
            {
                "question_code": "AIML-U3-102",
                "text": "Define precision and recall for imbalanced classification datasets.",
                "subject": "Artificial Intelligence & Machine Learning",
                "unit": 3,
                "topic": "Model Evaluation",
                "marks": 2,
                "difficulty": "Easy",
                "question_type": "Short Answer",
                "learning_outcome": "CO3",
                "tags": "metrics,classification",
            },
        ]
    )
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="question_bank_template.csv"'},
    )


@app.get("/api/questions/export")
def export_questions_csv(
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    rows = db.query(Question).order_by(Question.unit.asc(), Question.marks.asc()).all()
    data = [
        {
            "question_code": q.question_code,
            "text": q.text,
            "subject": q.subject,
            "unit": q.unit,
            "topic": q.topic,
            "marks": q.marks,
            "difficulty": q.difficulty,
            "question_type": q.question_type,
            "learning_outcome": q.learning_outcome,
            "tags": ",".join(q.tags or []),
        }
        for q in rows
    ]
    df = pd.DataFrame(data)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="smart_balancer_question_bank.csv"'},
    )


@app.post("/api/questions/upload")
async def upload_questions_file(
    file: UploadFile = File(...),
    skip_duplicates: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    filename = (file.filename or "").lower()
    raw = await file.read()
    try:
        if filename.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw))
        elif filename.endswith(".xlsx") or filename.endswith(".xls"):
            df = pd.read_excel(io.BytesIO(raw))
        else:
            raise HTTPException(status_code=400, detail="Only .csv, .xlsx, or .xls files are supported.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to read uploaded file: {exc}")

    # Normalize column headers
    df.columns = [str(c).strip().lower().replace(" ", "_").replace("-", "_") for c in df.columns]
    col_aliases = {
        "question_text": "text",
        "question": "text",
        "unit_number": "unit",
        "unit_no": "unit",
        "mark": "marks",
        "difficulty_level": "difficulty",
        "type": "question_type",
        "lo": "learning_outcome",
        "co": "learning_outcome",
        "id": "question_code",
        "code": "question_code",
        "subject_name": "subject",
    }
    df = df.rename(columns={k: v for k, v in col_aliases.items() if k in df.columns and v not in df.columns})

    required = {"text", "unit", "marks"}
    missing = required - set(df.columns)
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required column(s): {', '.join(sorted(missing))}. Download the CSV template for exact format.",
        )

    existing_texts = {re.sub(r"\s+", " ", q.text.lower().strip()) for q in db.query(Question).all()}
    imported = 0
    skipped = 0
    errors = []

    for idx, row in df.iterrows():
        try:
            text = str(row.get("text", "")).strip()
            if not text or text.lower() == "nan":
                continue
            norm = re.sub(r"\s+", " ", text.lower())
            if skip_duplicates and norm in existing_texts:
                skipped += 1
                continue

            subject = str(row.get("subject", "Artificial Intelligence & Machine Learning")).strip()
            if not subject or subject.lower() == "nan":
                subject = "Artificial Intelligence & Machine Learning"
            unit = int(float(row["unit"]))
            marks = int(float(row["marks"]))
            if marks not in (2, 5, 10):
                errors.append(f"Row {idx + 2}: Invalid marks '{marks}' (must be 2, 5, or 10).")
                continue
            topic = str(row.get("topic", f"Unit {unit} General")).strip()
            if not topic or topic.lower() == "nan":
                topic = f"Unit {unit} General"
            diff = _normalize_difficulty(str(row.get("difficulty", "Medium")))
            qtype = str(row.get("question_type", "Short Answer" if marks == 2 else "Descriptive")).strip()
            if not qtype or qtype.lower() == "nan":
                qtype = "Short Answer" if marks == 2 else "Descriptive"
            lo = str(row.get("learning_outcome", f"CO{min(unit, 5)}")).strip().upper()
            if not lo or lo == "NAN":
                lo = f"CO{min(unit, 5)}"
            raw_tags = str(row.get("tags", "")).strip()
            tags = [t.strip() for t in re.split(r"[,;|]", raw_tags) if t.strip() and t.strip().lower() != "nan"]

            raw_code = str(row.get("question_code", "")).strip()
            if not raw_code or raw_code.lower() == "nan" or db.query(Question).filter(Question.question_code == raw_code).first():
                code = _next_question_code(db, subject, unit)
            else:
                code = raw_code

            db.add(
                Question(
                    question_code=code,
                    text=text,
                    subject=subject,
                    unit=unit,
                    topic=topic,
                    marks=marks,
                    difficulty=diff,
                    question_type=qtype,
                    learning_outcome=lo,
                    tags=tags,
                )
            )
            db.flush()
            existing_texts.add(norm)
            imported += 1
        except Exception as exc:
            errors.append(f"Row {idx + 2}: {exc}")

    db.commit()
    return {
        "imported": imported,
        "skipped": skipped,
        "errors": errors[:20],
        "message": f"Imported {imported} question(s)" + (f", skipped {skipped} duplicate(s)." if skipped else "."),
    }


# ======================== BLUEPRINTS ========================
@app.get("/api/blueprints", response_model=List[BlueprintOut])
def list_blueprints(
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    rows = db.query(Blueprint).order_by(Blueprint.id.asc()).all()
    return [BlueprintOut.model_validate(b) for b in rows]


@app.post("/api/blueprints", response_model=BlueprintOut, status_code=status.HTTP_201_CREATED)
def create_blueprint(
    payload: BlueprintCreate,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp = Blueprint(**payload.model_dump(), owner_id=current_teacher.id)
    db.add(bp)
    db.commit()
    db.refresh(bp)
    return BlueprintOut.model_validate(bp)


@app.put("/api/blueprints/{blueprint_id}", response_model=BlueprintOut)
def update_blueprint(
    blueprint_id: int,
    payload: BlueprintUpdate,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp = db.query(Blueprint).filter(Blueprint.id == blueprint_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Blueprint not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(bp, k, v)
    db.commit()
    db.refresh(bp)
    return BlueprintOut.model_validate(bp)


@app.delete("/api/blueprints/{blueprint_id}")
def delete_blueprint(
    blueprint_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp = db.query(Blueprint).filter(Blueprint.id == blueprint_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Blueprint not found.")
    db.delete(bp)
    db.commit()
    return {"deleted": True, "id": blueprint_id}


@app.post("/api/blueprints/check-feasibility")
def check_feasibility_endpoint(
    payload: BlueprintCreate,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bank = [_q_to_dict(q) for q in db.query(Question).all()]
    bp_dict = payload.model_dump()
    subj = bp_dict.get("subject", "").strip().lower()
    pool = [q for q in bank if not subj or q["subject"].strip().lower() == subj]
    return check_bank_feasibility(pool, bp_dict)


@app.get("/api/blueprints/{blueprint_id}/feasibility")
def get_blueprint_feasibility(
    blueprint_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp = db.query(Blueprint).filter(Blueprint.id == blueprint_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Blueprint not found.")
    bank = [_q_to_dict(q) for q in db.query(Question).all()]
    bp_dict = _bp_to_dict(bp)
    subj = bp_dict.get("subject", "").strip().lower()
    pool = [q for q in bank if not subj or q["subject"].strip().lower() == subj]
    return check_bank_feasibility(pool, bp_dict)


# ======================== PAPER GENERATION & QUOTA CHECK ========================
@app.post("/api/papers/generate", response_model=GeneratedPaperOut)
def generate_paper(
    payload: GeneratePaperRequest,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp: Optional[Blueprint] = None
    if payload.blueprint_id:
        bp = db.query(Blueprint).filter(Blueprint.id == payload.blueprint_id).first()
        if not bp:
            raise HTTPException(status_code=404, detail="Selected blueprint not found.")

    if bp:
        bp_dict = _bp_to_dict(bp)
    else:
        bp_dict = {
            "name": "Custom Exam Blueprint",
            "college_name": current_teacher.institution,
            "department": f"Department of {current_teacher.department}",
            "subject": payload.subject or "Artificial Intelligence & Machine Learning",
            "subject_code": payload.subject_code or "AIML301",
            "exam_duration": payload.exam_duration or "2 Hours",
            "total_marks": payload.total_marks or 50,
            "num_units": payload.num_units or 5,
            "unit_marks": payload.unit_marks or {"1": 12, "2": 12, "3": 7, "4": 7, "5": 12},
            "difficulty_distribution": payload.difficulty_distribution or {"Easy": 14, "Medium": 21, "Hard": 15},
            "marks_distribution": payload.marks_distribution or {"2": 5, "5": 4, "10": 2},
            "question_type_distribution": payload.question_type_distribution or {},
            "required_learning_outcomes": payload.required_learning_outcomes or ["CO1", "CO2", "CO3", "CO4", "CO5"],
            "strict_difficulty": True,
            "strict_question_types": False,
            "allow_near_duplicates": False,
            "similarity_threshold": 0.78,
            "instructions": [
                "Answer all questions in Section A. Each question carries 2 marks.",
                "Answer all questions in Section B. Each question carries 5 marks.",
                "Answer all questions in Section C. Each question carries 10 marks.",
                "Draw neat diagrams and write clear formulations wherever necessary.",
            ],
        }

    # Apply explicit overrides from generator screen
    for field in [
        "subject", "subject_code", "college_name", "department", "exam_duration",
        "total_marks", "num_units", "unit_marks", "difficulty_distribution",
        "marks_distribution", "question_type_distribution", "required_learning_outcomes",
        "strict_difficulty", "strict_question_types",
    ]:
        val = getattr(payload, field, None)
        if val is not None:
            bp_dict[field] = val

    bank = [_q_to_dict(q) for q in db.query(Question).all()]
    result = generate_balanced_paper(
        bank,
        bp_dict,
        ai_focus=payload.ai_focus,
        use_live_ai=payload.use_live_ai,
        seed=payload.seed,
    )
    rep = result["validation_report"]

    paper = GeneratedPaper(
        title=payload.title or f"{bp_dict['name']} – Generated Paper",
        college_name=bp_dict.get("college_name", current_teacher.institution),
        department=bp_dict.get("department", f"Department of {current_teacher.department}"),
        subject=bp_dict["subject"],
        subject_code=bp_dict.get("subject_code", "AIML301"),
        exam_duration=bp_dict.get("exam_duration", "2 Hours"),
        total_marks=int(bp_dict["total_marks"]),
        achieved_marks=int(rep["achieved_marks"]),
        instructions=bp_dict.get("instructions") or [],
        questions_data=result["questions"],
        validation_report=rep,
        generation_trace=result["generation_trace"],
        ai_mode=result["ai_mode"],
        ai_focus=payload.ai_focus or "",
        compliance_score=rep["compliance_score"],
        status=rep["overall_status"],
        blueprint_id=bp.id if bp else None,
        owner_id=current_teacher.id,
    )
    db.add(paper)
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.get("/api/papers", response_model=List[GeneratedPaperOut])
def list_papers(
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    rows = db.query(GeneratedPaper).order_by(GeneratedPaper.created_at.desc()).all()
    return [GeneratedPaperOut.model_validate(p) for p in rows]


@app.get("/api/papers/{paper_id}", response_model=GeneratedPaperOut)
def get_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Generated paper not found.")
    return GeneratedPaperOut.model_validate(paper)


@app.delete("/api/papers/{paper_id}")
def delete_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Generated paper not found.")
    db.delete(paper)
    db.commit()
    return {"deleted": True, "id": paper_id}


def _recompute_paper_validation(paper: GeneratedPaper, db: Session) -> Dict[str, Any]:
    bp_dict: Dict[str, Any] = {}
    if paper.blueprint_id:
        bp = db.query(Blueprint).filter(Blueprint.id == paper.blueprint_id).first()
        if bp:
            bp_dict = _bp_to_dict(bp)
    if not bp_dict:
        # Derive a baseline blueprint dict from current paper properties
        bp_dict = {
            "subject": paper.subject,
            "total_marks": paper.total_marks,
            "unit_marks": {},
            "difficulty_distribution": {},
            "marks_distribution": {},
            "question_type_distribution": {},
            "required_learning_outcomes": [],
            "strict_difficulty": False,
            "strict_question_types": False,
        }
    bank = [_q_to_dict(q) for q in db.query(Question).filter(Question.subject == paper.subject).all()]
    rep = validate_paper_against_blueprint(paper.questions_data or [], bp_dict, available_bank=bank)
    paper.validation_report = rep
    paper.achieved_marks = rep["achieved_marks"]
    paper.compliance_score = rep["compliance_score"]
    paper.status = rep["overall_status"]
    return rep


@app.post("/api/papers/{paper_id}/revalidate", response_model=GeneratedPaperOut)
def revalidate_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    _recompute_paper_validation(paper, db)
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.post("/api/papers/{paper_id}/regenerate", response_model=GeneratedPaperOut)
def regenerate_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    bp = db.query(Blueprint).filter(Blueprint.id == paper.blueprint_id).first() if paper.blueprint_id else None
    if not bp:
        raise HTTPException(status_code=400, detail="Original blueprint no longer exists; generate a new paper from the Generator page.")
    bp_dict = _bp_to_dict(bp)
    bank = [_q_to_dict(q) for q in db.query(Question).all()]
    result = generate_balanced_paper(bank, bp_dict, ai_focus=paper.ai_focus or "", use_live_ai=False)
    rep = result["validation_report"]

    paper.questions_data = result["questions"]
    paper.validation_report = rep
    paper.generation_trace = result["generation_trace"]
    paper.achieved_marks = rep["achieved_marks"]
    paper.compliance_score = rep["compliance_score"]
    paper.status = rep["overall_status"]
    paper.ai_mode = result["ai_mode"]
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.get("/api/papers/{paper_id}/replacements/{question_id}")
def get_replacements(
    paper_id: int,
    question_id: int,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    bp = db.query(Blueprint).filter(Blueprint.id == paper.blueprint_id).first() if paper.blueprint_id else None
    bp_dict = _bp_to_dict(bp) if bp else {"subject": paper.subject, "total_marks": paper.total_marks}
    bank = [_q_to_dict(q) for q in db.query(Question).all()]
    candidates = find_replacement_candidates(bank, paper.questions_data or [], question_id, bp_dict)
    return {"old_question_id": question_id, "candidates": candidates}


@app.post("/api/papers/{paper_id}/replace", response_model=GeneratedPaperOut)
def replace_question_in_paper(
    paper_id: int,
    payload: ReplaceQuestionRequest,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    qs = list(paper.questions_data or [])
    idx = next((i for i, q in enumerate(qs) if int(q.get("id", -1)) == payload.old_question_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Question not found inside this paper.")

    if payload.new_question_id is not None:
        new_q_row = db.query(Question).filter(Question.id == payload.new_question_id).first()
        if not new_q_row:
            raise HTTPException(status_code=404, detail="Replacement question not found.")
        new_q = _q_to_dict(new_q_row)
    else:
        bp = db.query(Blueprint).filter(Blueprint.id == paper.blueprint_id).first() if paper.blueprint_id else None
        bp_dict = _bp_to_dict(bp) if bp else {"subject": paper.subject, "total_marks": paper.total_marks}
        bank = [_q_to_dict(q) for q in db.query(Question).all()]
        cands = find_replacement_candidates(bank, qs, payload.old_question_id, bp_dict)
        if not cands:
            raise HTTPException(status_code=400, detail="No suitable unique replacement question found.")
        new_q_row = db.query(Question).filter(Question.id == cands[0]["id"]).first()
        new_q = _q_to_dict(new_q_row)

    section_map = {2: "A", 5: "B", 10: "C"}
    qs[idx] = {
        **new_q,
        "section": section_map.get(int(new_q["marks"]), "B"),
        "ai_score": qs[idx].get("ai_score", 80.0),
    }
    qs = _sort_paper_questions(qs)
    for i, item in enumerate(qs, start=1):
        item["order"] = i
        item["section"] = section_map.get(int(item["marks"]), "B")

    paper.questions_data = qs
    _recompute_paper_validation(paper, db)
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.put("/api/papers/{paper_id}/question", response_model=GeneratedPaperOut)
def edit_question_in_paper(
    paper_id: int,
    payload: EditPaperQuestionRequest,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    qs = [dict(q) for q in (paper.questions_data or [])]
    target = next((q for q in qs if int(q.get("id", -1)) == payload.question_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Question not found in this paper.")

    for field in ["text", "topic", "marks", "difficulty", "question_type", "learning_outcome", "unit"]:
        val = getattr(payload, field, None)
        if val is not None:
            target[field] = val
    section_map = {2: "A", 5: "B", 10: "C"}
    target["section"] = section_map.get(int(target["marks"]), "B")
    qs = _sort_paper_questions(qs)
    for i, item in enumerate(qs, start=1):
        item["order"] = i

    paper.questions_data = qs
    _recompute_paper_validation(paper, db)
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.put("/api/papers/{paper_id}/meta", response_model=GeneratedPaperOut)
def update_paper_meta(
    paper_id: int,
    payload: UpdatePaperMetaRequest,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(paper, k, v)
    db.commit()
    db.refresh(paper)
    return GeneratedPaperOut.model_validate(paper)


@app.post("/api/quota-check/validate")
def validate_custom_selection(
    payload: ValidateCustomRequest,
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    bp = db.query(Blueprint).filter(Blueprint.id == payload.blueprint_id).first()
    if not bp:
        raise HTTPException(status_code=404, detail="Blueprint not found.")
    rows = db.query(Question).filter(Question.id.in_(payload.question_ids)).all()
    q_map = {q.id: _q_to_dict(q) for q in rows}
    # Preserve order including any intentional duplicate IDs passed by user
    selected = [q_map[qid] for qid in payload.question_ids if qid in q_map]
    bank = [_q_to_dict(q) for q in db.query(Question).filter(Question.subject == bp.subject).all()]
    return validate_paper_against_blueprint(selected, _bp_to_dict(bp), available_bank=bank)


# ======================== EXPORTS (PDF & DOCX) ========================
@app.get("/api/papers/{paper_id}/export/pdf")
def export_paper_pdf(
    paper_id: int,
    include_metadata: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    paper_dict = GeneratedPaperOut.model_validate(paper).model_dump()
    pdf_bytes = generate_pdf_bytes(paper_dict, include_metadata=include_metadata)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.title).strip("_") or f"paper_{paper.id}"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.pdf"'},
    )


@app.get("/api/papers/{paper_id}/export/docx")
def export_paper_docx(
    paper_id: int,
    include_metadata: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_teacher: Teacher = Depends(get_current_teacher),
):
    paper = db.query(GeneratedPaper).filter(GeneratedPaper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    paper_dict = GeneratedPaperOut.model_validate(paper).model_dump()
    docx_bytes = generate_docx_bytes(paper_dict, include_metadata=include_metadata)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.title).strip("_") or f"paper_{paper.id}"
    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.docx"'},
    )
