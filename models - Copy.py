from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    Boolean,
    Float,
    ForeignKey,
    JSON,
)
from sqlalchemy.orm import relationship
from database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Teacher(Base):
    __tablename__ = "teachers"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(180), unique=True, index=True, nullable=False)
    department = Column(String(120), default="Computer Science & AI-ML")
    institution = Column(String(200), default="National Institute of Engineering & Technology")
    password_hash = Column(String(256), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    blueprints = relationship("Blueprint", back_populates="owner")
    papers = relationship("GeneratedPaper", back_populates="owner")


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    question_code = Column(String(32), unique=True, index=True, nullable=False)
    text = Column(Text, nullable=False)
    subject = Column(String(150), index=True, nullable=False)
    unit = Column(Integer, index=True, nullable=False)
    topic = Column(String(150), nullable=False)
    marks = Column(Integer, index=True, nullable=False)  # 2, 5, or 10
    difficulty = Column(String(20), index=True, nullable=False)  # Easy, Medium, Hard
    question_type = Column(String(50), index=True, nullable=False)
    learning_outcome = Column(String(20), index=True, nullable=False)  # CO1..CO5
    tags = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class Blueprint(Base):
    __tablename__ = "blueprints"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(180), nullable=False)
    college_name = Column(String(220), default="National Institute of Engineering & Technology")
    department = Column(String(150), default="Department of Artificial Intelligence & Machine Learning")
    subject = Column(String(150), nullable=False)
    subject_code = Column(String(40), default="AIML301")
    exam_duration = Column(String(60), default="2 Hours")
    total_marks = Column(Integer, default=50, nullable=False)
    num_units = Column(Integer, default=5, nullable=False)

    # Dict mapping str(unit_num) -> target marks, e.g. {"1": 12, "2": 12, "3": 7, "4": 7, "5": 12}
    unit_marks = Column(JSON, nullable=False)

    # Dict mapping difficulty -> target marks, e.g. {"Easy": 14, "Medium": 24, "Hard": 12}
    difficulty_distribution = Column(JSON, nullable=False)

    # Dict mapping str(marks) -> question count, e.g. {"2": 5, "5": 4, "10": 2}
    marks_distribution = Column(JSON, nullable=False)

    # Dict mapping question_type -> minimum/target question count (0 means optional/unrestricted)
    question_type_distribution = Column(JSON, default=dict)

    # List of required learning outcomes e.g. ["CO1", "CO2", "CO3", "CO4", "CO5"]
    required_learning_outcomes = Column(JSON, default=list)

    # Tolerance flags
    strict_difficulty = Column(Boolean, default=True)
    strict_question_types = Column(Boolean, default=False)
    allow_near_duplicates = Column(Boolean, default=False)
    similarity_threshold = Column(Float, default=0.78)

    instructions = Column(
        JSON,
        default=lambda: [
            "Answer all questions in Section A. Each question carries 2 marks.",
            "Answer all questions in Section B. Each question carries 5 marks.",
            "Answer all questions in Section C. Each question carries 10 marks.",
            "Draw neat diagrams and write clear mathematical formulations wherever necessary.",
            "Assume suitable missing data clearly, if required.",
        ],
    )
    description = Column(Text, default="")
    owner_id = Column(Integer, ForeignKey("teachers.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    owner = relationship("Teacher", back_populates="blueprints")
    papers = relationship("GeneratedPaper", back_populates="blueprint")


class GeneratedPaper(Base):
    __tablename__ = "generated_papers"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    college_name = Column(String(220), nullable=False)
    department = Column(String(150), default="Department of Artificial Intelligence & Machine Learning")
    subject = Column(String(150), nullable=False)
    subject_code = Column(String(40), default="AIML301")
    exam_duration = Column(String(60), default="2 Hours")
    total_marks = Column(Integer, default=50)
    achieved_marks = Column(Integer, default=0)
    instructions = Column(JSON, default=list)

    # List of question snapshot dicts so historical papers remain editable & intact
    questions_data = Column(JSON, nullable=False, default=list)

    # Validation report dict from quota_checker
    validation_report = Column(JSON, nullable=False, default=dict)

    # Step-by-step trace of selection & repair
    generation_trace = Column(JSON, default=list)

    # AI engine metadata
    ai_mode = Column(String(80), default="Smart Local Engine")
    ai_focus = Column(String(300), default="")
    compliance_score = Column(Float, default=0.0)
    status = Column(String(30), default="valid")  # valid | warning | invalid

    blueprint_id = Column(Integer, ForeignKey("blueprints.id"), nullable=True)
    owner_id = Column(Integer, ForeignKey("teachers.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    blueprint = relationship("Blueprint", back_populates="papers")
    owner = relationship("Teacher", back_populates="papers")
