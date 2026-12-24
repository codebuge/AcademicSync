from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer, model_validator
from typing import List, Optional
from datetime import date, datetime

# --- User Schemas ---
class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None

class UserCreate(UserBase):
    password: str
    current_semester: int = Field(1, ge=1, le=12)

class UserResponse(UserBase):
    id: str
    role: str
    current_semester: int
    email_reminders: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class SemesterStatusResponse(BaseModel):
    current_semester: int
    label: str
    graded_count: int
    missing: List[str]
    ready: bool
    reason: Optional[str] = None

class SemesterUpdate(BaseModel):
    current_semester: Optional[int] = Field(None, ge=1, le=12)

class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    email_reminders: Optional[bool] = None



# --- Mark Schemas ---
class MarkBase(BaseModel):
    # min_length=1 on the text fields: an empty course name was accepted and
    # stored, producing a nameless row in the transcript and in every
    # impact/recommendation list built from it.
    course_name: str = Field(..., min_length=1)
    score: float = Field(..., ge=0, le=100)
    max_score: float = Field(100.0, gt=0)
    semester: str = Field(..., min_length=1)
    credit_hours: float = Field(..., gt=0, le=19)
    letter_grade: Optional[str] = None

class MarkCreate(MarkBase):
    student_id: Optional[str] = None
    status: Optional[str] = "verified"
    # Id of the earlier attempt this mark retakes, if any.
    retake_of_mark_id: Optional[str] = None

class MarkUpdate(BaseModel):
    course_name: Optional[str] = None
    score: Optional[float] = Field(None, ge=0, le=100)
    max_score: Optional[float] = Field(None, gt=0)
    semester: Optional[str] = None
    credit_hours: Optional[float] = Field(None, gt=0, le=19)
    letter_grade: Optional[str] = None
    status: Optional[str] = None
    retake_of_mark_id: Optional[str] = None

class MarkResponse(MarkBase):
    id: str
    student_id: str
    status: str
    source: str
    retake_of_mark_id: Optional[str] = None
    # True when another attempt at the course counts instead. Filled by GET /marks.
    replaced: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Transcript Schemas ---
class TranscriptResponse(BaseModel):
    id: str
    student_id: str
    semester: Optional[str] = None
    transcript_pdf_url: str
    screenshot_url: Optional[str] = None
    status: str
    parse_status: str
    verified_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Grading Scale Schemas ---
class GradingScaleRowInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    letter_grade: str = Field(..., min_length=1, max_length=10)
    min_percent: float = Field(..., ge=0, le=100)
    gpa_points: float = Field(..., ge=0, le=5.0)

class GradingScaleUpdate(BaseModel):
    rows: List[GradingScaleRowInput] = Field(..., min_length=1, max_length=30)

class GradingScaleResponse(BaseModel):
    rows: List[GradingScaleRowInput]
    is_default: bool

class GradingScaleRowResponse(BaseModel):
    id: str
    user_id: str
    min_percent: Optional[float] = None
    max_percent: Optional[float] = None
    letter_grade: str
    gpa_points: Optional[float] = None
    sort_order: int

    model_config = ConfigDict(from_attributes=True)


# --- OCR / Transcript Parser Schemas ---
class OcrExtractedMark(BaseModel):
    course_name: str
    credit_hours: float
    score: float
    confidence: float
    flagged: bool

class OcrResponse(BaseModel):
    source: str  # "google_vision" or "mock_fallback"
    marks: List[OcrExtractedMark]
    flagged: bool
    low_confidence_fields: List[str]

class OcrGradingScaleResponse(BaseModel):
    rows: List[GradingScaleRowResponse]
    flagged: bool
    error_code: Optional[str] = None


# --- Public Calculator Schemas ---
class CourseInput(BaseModel):
    course_name: str
    credit_hours: float = Field(..., ge=0.5, le=6.0)
    score: float = Field(..., ge=0.0, le=100.0)

class PublicGpaRequest(BaseModel):
    courses: List[CourseInput]
    grading_scale: str = "4.0" # "4.0" | "5.0" | "percentage"

class CourseBreakdown(BaseModel):
    course_name: str
    letter_grade: str
    grade_points: float

class PublicGpaResponse(BaseModel):
    gpa: float
    total_credit_hours: float
    course_breakdown: List[CourseBreakdown]


# --- Calculation Schemas ---
class GpaResponse(BaseModel):
    semester: str
    gpa: float
    total_credits: float

class CgpaResponse(BaseModel):
    cgpa: float
    total_verified_credits: float
    verified_semesters_count: int

class GpaHistoryResponse(BaseModel):
    # id/created_at/updated_at are optional because a trend point is not
    # always a stored row: when no gpa_history rows exist (SQLite, or before
    # the Postgres trigger has run) the endpoint computes the trend from
    # verified marks on the fly. Requiring them made that fallback fail
    # response validation and return 500 instead of the trend.
    id: Optional[str] = None
    student_id: str
    semester: str
    gpa: float
    cgpa_at_time: Optional[float] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# --- Projection & Analysis Schemas ---
class ProjectionResponse(BaseModel):
    target_cgpa: float
    remaining_semesters: int
    required_gpa: float
    achievable: bool

class ReconciliationResponse(BaseModel):
    verified_count: int
    new_count: int
    unmatched: List[str]

class SemesterAnalysis(BaseModel):
    semester_name: str
    gpa: float
    verified_only_gpa: float
    status: str
    credits: float

class PerformanceAnalysisResponse(BaseModel):
    cgpa: float
    semesters_performance: List[SemesterAnalysis]
    total_courses_count: int
    verification_summary: dict
    projection: Optional[ProjectionResponse] = None



# ---------------------------------------------------------------------------
# AI Academic Planning & GPA Prediction module
# ---------------------------------------------------------------------------

# --- Course impact ---
class CourseImpactResponse(BaseModel):
    course_id: str
    course_name: str
    semester: str
    credit_hours: float
    grade_points: float
    letter_grade: str
    impact_score: float
    rationale: str


# --- Goals ---
class GoalCreate(BaseModel):
    target_gpa: float = Field(..., gt=0, le=5.0)
    target_type: str = Field(..., pattern="^(semester|cumulative)$")
    target_semester: Optional[str] = None


class GoalResponse(BaseModel):
    id: str
    student_id: str
    target_gpa: float
    target_type: str
    target_semester: Optional[str] = None
    achieved_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ScenarioResultResponse(BaseModel):
    achievable: bool
    already_exceeded: bool
    required_avg_grade_points: Optional[float] = None
    projected_gpa: float
    assumed_grade_points: float


class ProjectionScenariosResponse(BaseModel):
    current_gpa: float
    target_gpa: float
    completed_credit_hours: float
    remaining_credit_hours: float
    has_remaining_courses: bool
    best_case: ScenarioResultResponse
    expected_case: ScenarioResultResponse
    worst_case: ScenarioResultResponse


# --- Planned courses ---
class PlannedCourseCreate(BaseModel):
    semester: str
    course_name: str
    credit_hours: float = Field(..., gt=0, le=19)
    expected_grade_min: Optional[str] = None
    expected_grade_max: Optional[str] = None


class CoursePart(BaseModel):
    """One graded piece of a course: a quiz, an assignment, an exam."""
    name: str = Field(..., min_length=1, max_length=40)
    weight: float = Field(..., gt=0, le=100)  # percent of the course grade
    score: Optional[float] = Field(None, ge=0)  # None until it is graded
    out_of: float = Field(100, gt=0, le=10000)
    due: Optional[date] = None

    @field_serializer("due")
    def due_as_text(self, due: Optional[date]) -> Optional[str]:  # parts are stored as JSON
        return due.isoformat() if due else None

    @model_validator(mode="after")
    def score_fits(self):
        if self.score is not None and self.score > self.out_of:
            raise ValueError("score cannot be higher than out_of")
        return self


class PlannedCourseUpdate(BaseModel):
    semester: Optional[str] = None
    course_name: Optional[str] = None
    credit_hours: Optional[float] = Field(None, gt=0, le=19)
    expected_grade_min: Optional[str] = None
    expected_grade_max: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(planned|converted_to_real|dropped)$")
    parts: Optional[List[CoursePart]] = Field(None, max_length=30)


class PlannedCourseComplete(BaseModel):
    score: float = Field(..., ge=0, le=100)


class PlannedCourseResponse(BaseModel):
    id: str
    student_id: str
    semester: str
    course_name: str
    credit_hours: float
    expected_grade_min: Optional[str] = None
    expected_grade_max: Optional[str] = None
    status: str
    parts: List[CoursePart] = []
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LoadAssessmentResponse(BaseModel):
    semester: str
    planned_credit_hours: float
    baseline_credit_hours: float
    baseline_is_estimated: bool
    course_count: int
    flag: str


# --- Simulator ---
class SimulateRequest(BaseModel):
    hypothetical_grades: dict = Field(default_factory=dict)


class SimulatedCourseResponse(BaseModel):
    planned_course_id: str
    course_name: str
    credit_hours: float
    hypothetical_grade: str
    grade_points: float


class SimulationResponse(BaseModel):
    current_gpa: float
    projected_gpa: float
    delta_from_current: float
    simulated_credit_hours: float
    courses: List[SimulatedCourseResponse]
    ignored_course_ids: List[str]


class SavedPlanCreate(BaseModel):
    name: str
    hypothetical_grades: dict = Field(default_factory=dict)


class SavedPlanResponse(BaseModel):
    id: str
    student_id: str
    name: str
    scenario: dict
    projected_gpa: Optional[float] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Notifications ---
class NotificationResponse(BaseModel):
    id: str
    student_id: str
    type: str
    payload: dict
    read_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Recommendations & coach ---
class RecommendationResponse(BaseModel):
    course_id: str
    course_name: str
    semester: str
    priority_rank: int
    credit_hours: float
    current_grade_points: float
    current_letter_grade: str
    max_grade_points: float
    points_needed_for_goal: Optional[float] = None
    gpa_delta_if_improved: float


class CoachAdviceRequest(BaseModel):
    goal_id: Optional[str] = None


class CoachAdviceResponse(BaseModel):
    advice: List[str]
    source_validated: bool
    reason: Optional[str] = None
    recommendations: List[RecommendationResponse]


# --- Dashboard ---
class GpaTrendPoint(BaseModel):
    semester: str
    gpa: float
    cumulative_gpa: float
    credit_hours: float


class DashboardSummaryResponse(BaseModel):
    current_cgpa: float
    total_credit_hours: float
    completed_semesters: int
    target_gpa: Optional[float] = None
    goal_id: Optional[str] = None
    projected_graduation_gpa: Optional[float] = None
    goal_progress_percent: Optional[float] = None
    scenarios: Optional[ProjectionScenariosResponse] = None
    gpa_trend: List[GpaTrendPoint]
    top_recommendations: List[RecommendationResponse]
    unread_notifications: int


# --- Semester comparison (GET /api/gpa/history) ---
class SemesterComparison(BaseModel):
    semester: str
    gpa: float
    cumulative_gpa: float
    credit_hours: float
    course_count: int
    # letter grade -> number of courses, for the stacked distribution bar
    grade_distribution: dict


class GpaHistoryComparisonResponse(BaseModel):
    semesters: List[SemesterComparison]
    overall_cgpa: float
    total_credit_hours: float
    grade_distribution: dict
