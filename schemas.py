from datetime import datetime
from typing import List, Dict, Optional, Any
from pydantic import BaseModel, Field, ConfigDict


# --- Auth ---
class TeacherRegister(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=6, max_length=128)
    department: str = "Computer Science & AI-ML"
    institution: str = "National Institute of Engineering & Technology"


class TeacherLogin(BaseModel):
    email: str
    password: str


class TeacherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str
    department: str
    institution: str
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    teacher: TeacherOut


# --- Questions ---
class QuestionBase(BaseModel):
    question_code: Optional[str] = None
    text: str = Field(..., min_length=5)
    subject: str = Field(..., min_length=2)
    unit: int = Field(..., ge=1, le=20)
    topic: str = Field(..., min_length=2)
    marks: int = Field(..., description="2, 5, or 10")
    difficulty: str = Field(..., description="Easy, Medium, or Hard")
    question_type: str = Field(..., min_length=2)
    learning_outcome: str = Field(..., min_length=2)
    tags: List[str] = Field(default_factory=list)


class QuestionCreate(QuestionBase):
    pass


class QuestionUpdate(BaseModel):
    question_code: Optional[str] = None
    text: Optional[str] = None
    subject: Optional[str] = None
    unit: Optional[int] = Field(default=None, ge=1, le=20)
    topic: Optional[str] = None
    marks: Optional[int] = None
    difficulty: Optional[str] = None
    question_type: Optional[str] = None
    learning_outcome: Optional[str] = None
    tags: Optional[List[str]] = None


class QuestionOut(QuestionBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    question_code: str
    created_at: datetime
    updated_at: datetime


# --- Blueprints ---
class BlueprintBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    college_name: str = "National Institute of Engineering & Technology"
    department: str = "Department of Artificial Intelligence & Machine Learning"
    subject: str = "Artificial Intelligence & Machine Learning"
    subject_code: str = "AIML301"
    exam_duration: str = "2 Hours"
    total_marks: int = Field(default=50, ge=5, le=200)
    num_units: int = Field(default=5, ge=1, le=20)
    unit_marks: Dict[str, int]
    difficulty_distribution: Dict[str, int]
    marks_distribution: Dict[str, int]
    question_type_distribution: Dict[str, int] = Field(default_factory=dict)
    required_learning_outcomes: List[str] = Field(default_factory=list)
    strict_difficulty: bool = True
    strict_question_types: bool = False
    allow_near_duplicates: bool = False
    similarity_threshold: float = Field(default=0.78, ge=0.5, le=1.0)
    instructions: List[str] = Field(default_factory=list)
    description: str = ""


class BlueprintCreate(BlueprintBase):
    pass


class BlueprintUpdate(BaseModel):
    name: Optional[str] = None
    college_name: Optional[str] = None
    department: Optional[str] = None
    subject: Optional[str] = None
    subject_code: Optional[str] = None
    exam_duration: Optional[str] = None
    total_marks: Optional[int] = None
    num_units: Optional[int] = None
    unit_marks: Optional[Dict[str, int]] = None
    difficulty_distribution: Optional[Dict[str, int]] = None
    marks_distribution: Optional[Dict[str, int]] = None
    question_type_distribution: Optional[Dict[str, int]] = None
    required_learning_outcomes: Optional[List[str]] = None
    strict_difficulty: Optional[bool] = None
    strict_question_types: Optional[bool] = None
    allow_near_duplicates: Optional[bool] = None
    similarity_threshold: Optional[float] = None
    instructions: Optional[List[str]] = None
    description: Optional[str] = None


class BlueprintOut(BlueprintBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime


# --- Paper Generation ---
class GeneratePaperRequest(BaseModel):
    blueprint_id: Optional[int] = None
    title: Optional[str] = None
    college_name: Optional[str] = None
    department: Optional[str] = None
    subject: Optional[str] = None
    subject_code: Optional[str] = None
    exam_duration: Optional[str] = None
    total_marks: Optional[int] = None
    num_units: Optional[int] = None
    difficulty_distribution: Optional[Dict[str, int]] = None
    question_type_distribution: Optional[Dict[str, int]] = None
    unit_marks: Optional[Dict[str, int]] = None
    marks_distribution: Optional[Dict[str, int]] = None
    required_learning_outcomes: Optional[List[str]] = None
    strict_difficulty: Optional[bool] = None
    strict_question_types: Optional[bool] = None
    ai_focus: str = ""
    use_live_ai: bool = True
    seed: Optional[int] = None


class ReplaceQuestionRequest(BaseModel):
    old_question_id: int
    new_question_id: Optional[int] = None  # If None, auto-pick best valid replacement


class EditPaperQuestionRequest(BaseModel):
    question_id: int
    text: Optional[str] = None
    topic: Optional[str] = None
    marks: Optional[int] = None
    difficulty: Optional[str] = None
    question_type: Optional[str] = None
    learning_outcome: Optional[str] = None
    unit: Optional[int] = None


class UpdatePaperMetaRequest(BaseModel):
    title: Optional[str] = None
    college_name: Optional[str] = None
    department: Optional[str] = None
    subject: Optional[str] = None
    subject_code: Optional[str] = None
    exam_duration: Optional[str] = None
    instructions: Optional[List[str]] = None


class ValidateCustomRequest(BaseModel):
    blueprint_id: int
    question_ids: List[int]


class GeneratedPaperOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    college_name: str
    department: str
    subject: str
    subject_code: str
    exam_duration: str
    total_marks: int
    achieved_marks: int
    instructions: List[str]
    questions_data: List[Dict[str, Any]]
    validation_report: Dict[str, Any]
    generation_trace: List[Dict[str, Any]]
    ai_mode: str
    ai_focus: str
    compliance_score: float
    status: str
    blueprint_id: Optional[int] = None
    owner_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
