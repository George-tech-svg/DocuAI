"""Validated outputs and inputs for school and student workflows."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field, HttpUrl, model_validator


class SchoolEvidence(BaseModel):
    value: str = Field(min_length=1, max_length=1200)
    source_id: str = Field(pattern=r'^C\d+$')
    quote: str = Field(min_length=3, max_length=700)


class CBCWeek(BaseModel):
    week: int = Field(ge=1, le=52)
    strand: SchoolEvidence
    sub_strand: SchoolEvidence
    specific_learning_outcomes: list[SchoolEvidence] = Field(min_length=1, max_length=8)
    learning_experiences: list[SchoolEvidence] = Field(min_length=1, max_length=8)
    key_inquiry_questions: list[SchoolEvidence] = Field(min_length=1, max_length=6)
    resources: list[SchoolEvidence] = Field(default_factory=list, max_length=10)
    assessment: list[SchoolEvidence] = Field(min_length=1, max_length=8)
    reflection: str = Field(default='To be completed by the teacher after the lesson.', max_length=500)


class CBCPlanOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    grade: str
    learning_area: str
    term: str
    weeks: list[CBCWeek] = Field(min_length=1, max_length=16)
    disclaimer: str = 'Draft for teacher review. Check each outcome against the cited KICD curriculum source.'


class ExamQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=3000)
    topic: str = Field(min_length=1, max_length=180)
    section: str = Field(min_length=1, max_length=100)
    marks: int = Field(ge=1, le=100)
    difficulty: str = Field(pattern=r'^(easy|moderate|challenging)$')
    marking_points: list[SchoolEvidence] = Field(min_length=1, max_length=20)
    evidence: list[SchoolEvidence] = Field(min_length=1, max_length=8)


class ExamOutput(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    instructions: list[str] = Field(default_factory=list, max_length=15)
    questions: list[ExamQuestion] = Field(min_length=1, max_length=100)
    total_marks: int = Field(ge=1, le=1000)
    disclaimer: str = 'Draft assessment for teacher review. Check it against the selected class materials.'


class RegeneratedQuestionOutput(BaseModel):
    question: ExamQuestion


class StudyCard(BaseModel):
    front: str = Field(min_length=1, max_length=500)
    back: str = Field(min_length=1, max_length=1200)
    topic: str = Field(min_length=1, max_length=160)
    evidence: SchoolEvidence


class QuizQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    options: list[str] = Field(min_length=2, max_length=6)
    correct_index: int = Field(ge=0, le=5)
    explanation: str = Field(min_length=2, max_length=1000)
    topic: str = Field(min_length=1, max_length=160)
    evidence: SchoolEvidence

    @model_validator(mode='after')
    def correct_choice_exists(self):
        if self.correct_index >= len(self.options):
            raise ValueError('correct_index must point to an available option')
        return self


class StudyOutput(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    summary: str | None = Field(default=None, max_length=8000)
    summary_evidence: list[SchoolEvidence] = Field(default_factory=list, max_length=30)
    flashcards: list[StudyCard] = Field(default_factory=list, max_length=40)
    questions: list[QuizQuestion] = Field(default_factory=list, max_length=40)
    disclaimer: str = 'Study support only. Check explanations against your class notes.'


class ClassMessageOutput(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: str = Field(pattern=r'^(English|Kiswahili)$')
    tone: str = Field(min_length=2, max_length=80)
    review_notice: str = 'Review and edit before sharing. This tool does not send the message.'


class CBCPlanRequest(BaseModel):
    grade: str = Field(min_length=1, max_length=80)
    learning_area: str = Field(min_length=2, max_length=120)
    strand: str | None = Field(default=None, max_length=160)
    term: str = Field(min_length=1, max_length=80)
    weeks: int = Field(ge=1, le=16)
    organization_id: UUID | None = None


class SchoolSourceRequest(BaseModel):
    document_id: UUID | None = None
    topic: str | None = Field(default=None, min_length=2, max_length=300)
    organization_id: UUID | None = None


class ExamRequest(SchoolSourceRequest):
    title: str = Field(default='Class assessment', min_length=2, max_length=180)
    question_count: int = Field(default=10, ge=1, le=50)
    total_marks: int = Field(default=40, ge=1, le=500)
    difficulty_mix: dict[str, int] = Field(default_factory=lambda: {'easy': 4, 'moderate': 4, 'challenging': 2})

    @model_validator(mode='after')
    def validate_difficulty_mix(self):
        if set(self.difficulty_mix) != {'easy', 'moderate', 'challenging'}:
            raise ValueError('difficulty_mix must include easy, moderate, and challenging counts')
        if any(value < 0 for value in self.difficulty_mix.values()) or sum(self.difficulty_mix.values()) != self.question_count:
            raise ValueError('difficulty counts must be non-negative and add up to question_count')
        return self


class StudyRequest(SchoolSourceRequest):
    mode: str = Field(pattern=r'^(summary|flashcards|quiz|simple|swahili)$')
    item_count: int = Field(default=10, ge=1, le=40)
    guardian_permission_confirmed: bool = False


class MessageDraftRequest(BaseModel):
    purpose: str = Field(min_length=2, max_length=300)
    audience: str = Field(default='parents and learners', min_length=2, max_length=180)
    language: str = Field(pattern=r'^(en|sw)$')
    tone: str = Field(default='warm and clear', max_length=100)


class QuizAttemptRequest(BaseModel):
    answers: dict[str, int] = Field(max_length=60)


class ExamEditRequest(BaseModel):
    output: ExamOutput


class SchoolRunEditRequest(BaseModel):
    output: dict


class RegenerateQuestionRequest(BaseModel):
    question_index: int = Field(ge=0, le=99)


class StudentTermEndRequest(BaseModel):
    remove_at: datetime | None


class SchoolPlanSeats(BaseModel):
    organization_id: UUID
    teacher_seat_limit: int = Field(ge=1, le=5000)
    student_seat_limit: int = Field(ge=1, le=50000)
