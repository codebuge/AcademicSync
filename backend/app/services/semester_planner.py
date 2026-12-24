"""
CRUD over planned_courses plus the course-load balance heuristic.

Planned courses are deliberately a separate table from `marks`: they are not
real grades, so they can never bypass SemesterGuard's mark lifecycle
(rule.md section 5). Only complete_planned_course() writes to `marks`, when
the student enters the real grade.
"""
from typing import Any, List, Optional, TypedDict

from sqlalchemy.orm import Session

from app.db.models import GradingScaleRow, Mark, PlannedCourse
from app.services.calculations import (
    DEFAULT_CREDITS_PER_SEMESTER,
    GPA_ELIGIBLE_STATUSES,
    UnknownGradeError,
    letter_to_grade_points,
    score_to_letter,
)
from app.services.pdf_parser import courses_match

VALID_PLANNED_STATUSES = ("planned", "converted_to_real", "dropped")

# A semester is "heavy" above this multiple of the student's own historical
# average load, "light" below the lower one. Thresholds live here so the
# heuristic can be tuned without touching call sites.
HEAVY_LOAD_MULTIPLIER = 1.25
LIGHT_LOAD_MULTIPLIER = 0.75


class PlannerValidationError(ValueError):
    """Raised for invalid planned-course input. Callers map this to HTTP 422."""


class LoadAssessment(TypedDict):
    semester: str
    planned_credit_hours: float
    baseline_credit_hours: float
    baseline_is_estimated: bool
    course_count: int
    flag: str  # balanced | heavy | light


def _validate_expected_grade(label: str, grade: Optional[str]) -> Optional[str]:
    """
    Expected grades are optional, but a supplied one must be a real grade.
    Excluded codes (I/P/NP/W) are rejected: you cannot *plan* to take an
    Incomplete, and accepting one would put a gradeless course into a
    projection.
    """
    if grade is None or not str(grade).strip():
        return None
    cleaned = str(grade).strip().upper()
    try:
        points = letter_to_grade_points(cleaned)
    except UnknownGradeError:
        raise PlannerValidationError(label + " '" + str(grade) + "' is not a recognised grade")
    if points is None:
        raise PlannerValidationError(
            label + " cannot be an excluded grade code (I/P/NP/W) — it carries no grade points"
        )
    return cleaned


def add_planned_course(
    db: Session,
    student_id: str,
    semester: str,
    course_name: str,
    credit_hours: float,
    expected_grade_min: Optional[str] = None,
    expected_grade_max: Optional[str] = None,
) -> PlannedCourse:
    """
    Adds a course the student intends to take.

    Raises PlannerValidationError for a blank name/semester, non-positive
    credit hours, or an expected grade that isn't a real scored grade.
    """
    if not (course_name or "").strip():
        raise PlannerValidationError("course_name is required")
    if not (semester or "").strip():
        raise PlannerValidationError("semester is required")
    if credit_hours is None or credit_hours <= 0:
        raise PlannerValidationError("credit_hours must be greater than 0")

    gmin = _validate_expected_grade("expected_grade_min", expected_grade_min)
    gmax = _validate_expected_grade("expected_grade_max", expected_grade_max)

    course = PlannedCourse(
        student_id=student_id,
        semester=semester.strip(),
        course_name=course_name.strip(),
        credit_hours=float(credit_hours),
        expected_grade_min=gmin,
        expected_grade_max=gmax,
        status="planned",
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


def list_planned_courses(
    db: Session,
    student_id: str,
    semester: Optional[str] = None,
) -> List[PlannedCourse]:
    q = db.query(PlannedCourse).filter(PlannedCourse.student_id == student_id)
    if semester:
        q = q.filter(PlannedCourse.semester == semester)
    return q.order_by(PlannedCourse.created_at.asc()).all()


def get_planned_course(db: Session, student_id: str, course_id: str) -> Optional[PlannedCourse]:
    """Scoped to its owner — another student's id returns None."""
    return db.query(PlannedCourse).filter(
        PlannedCourse.id == course_id,
        PlannedCourse.student_id == student_id,
    ).first()


def update_planned_course(
    db: Session,
    student_id: str,
    course_id: str,
    **fields: Any,
) -> Optional[PlannedCourse]:
    """
    Patches a planned course. Unknown keys and None values are ignored so a
    partial PATCH doesn't blank out untouched columns.
    """
    course = get_planned_course(db, student_id, course_id)
    if course is None:
        return None

    if fields.get("course_name") is not None:
        name = str(fields["course_name"]).strip()
        if not name:
            raise PlannerValidationError("course_name cannot be blank")
        course.course_name = name

    if fields.get("semester") is not None:
        semester = str(fields["semester"]).strip()
        if not semester:
            raise PlannerValidationError("semester cannot be blank")
        course.semester = semester

    if fields.get("credit_hours") is not None:
        credits = float(fields["credit_hours"])
        if credits <= 0:
            raise PlannerValidationError("credit_hours must be greater than 0")
        course.credit_hours = credits

    if "expected_grade_min" in fields and fields["expected_grade_min"] is not None:
        course.expected_grade_min = _validate_expected_grade(
            "expected_grade_min", fields["expected_grade_min"]
        )

    if "expected_grade_max" in fields and fields["expected_grade_max"] is not None:
        course.expected_grade_max = _validate_expected_grade(
            "expected_grade_max", fields["expected_grade_max"]
        )

    if fields.get("status") is not None:
        status = str(fields["status"]).strip()
        if status not in VALID_PLANNED_STATUSES:
            raise PlannerValidationError(
                "status must be one of " + str(VALID_PLANNED_STATUSES)
            )
        course.status = status

    if fields.get("parts") is not None:
        # The small allowance is for weights like 33.33 or 14.3.
        if sum(p["weight"] for p in fields["parts"]) > 100.05:
            raise PlannerValidationError("The weights add up to more than 100%.")
        course.parts = fields["parts"]

    db.commit()
    db.refresh(course)
    return course


def complete_planned_course(
    db: Session, student_id: str, course_id: str, score: float
) -> Optional[Mark]:
    """Records the real grade as a mark and closes the plan, in one transaction."""
    # Locked so a double click cannot create two marks.
    course = db.query(PlannedCourse).filter(
        PlannedCourse.id == course_id, PlannedCourse.student_id == student_id,
    ).with_for_update().first()
    if course is None:
        return None
    if course.status != "planned":
        raise PlannerValidationError(f"{course.course_name} is not waiting for a grade.")
    same_semester = db.query(Mark).filter(
        Mark.student_id == student_id, Mark.semester == course.semester,
    ).all()
    if any(courses_match(m.course_name, course.course_name) for m in same_semester):
        raise PlannerValidationError(
            f"{course.course_name} already has a mark in {course.semester}. "
            "Remove it from the planner, or edit the mark instead."
        )

    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == student_id).all()
    mark = Mark(
        student_id=student_id, course_name=course.course_name, semester=course.semester,
        credit_hours=course.credit_hours, score=score,
        letter_grade=score_to_letter(score, scale_rows), status="verified", source="manual",
    )
    course.status = "converted_to_real"
    db.add(mark)
    db.commit()
    db.refresh(mark)
    return mark


def delete_planned_course(db: Session, student_id: str, course_id: str) -> bool:
    course = get_planned_course(db, student_id, course_id)
    if course is None:
        return False
    db.delete(course)
    db.commit()
    return True


def historical_mean_semester_credits(db: Session, student_id: str) -> Optional[float]:
    """
    Mean credit hours per completed semester, from verified/locked marks.

    Returns None when the student has no completed semester to average, so
    callers flag the baseline as an estimate rather than presenting a default
    as the student's own history.
    """
    marks = [
        m for m in db.query(Mark).filter(Mark.student_id == student_id).all()
        if (m.status or "").lower() in GPA_ELIGIBLE_STATUSES
    ]
    if not marks:
        return None

    per_semester: dict = {}
    for m in marks:
        per_semester[m.semester] = per_semester.get(m.semester, 0.0) + (m.credit_hours or 0.0)
    if not per_semester:
        return None
    return sum(per_semester.values()) / len(per_semester)


def evaluate_course_load(db: Session, student_id: str, semester: str) -> LoadAssessment:
    """
    Flags a planned semester as 'heavy', 'light' or 'balanced' against the
    student's own historical average semester load.

    Only 'planned' courses count — dropped ones don't make a semester heavy.
    With no completed semesters to compare against, the baseline falls back
    to DEFAULT_CREDITS_PER_SEMESTER and baseline_is_estimated is True, so the
    UI can say so instead of implying it knows the student's habits.

    ponytail: v1 uses credit hours alone as the difficulty proxy — a semester
    of four hard 3-credit courses reads the same as four easy ones. Add a
    difficulty tag to planned_courses and weight by it when course-difficulty
    metadata exists (architecture.md section 2.3).
    """
    courses = [
        c for c in list_planned_courses(db, student_id, semester)
        if c.status == "planned"
    ]
    planned_credits = sum(c.credit_hours or 0.0 for c in courses)

    historical = historical_mean_semester_credits(db, student_id)
    baseline_is_estimated = historical is None
    baseline = historical if historical is not None else DEFAULT_CREDITS_PER_SEMESTER

    if planned_credits <= 0:
        flag = "light"
    elif planned_credits > baseline * HEAVY_LOAD_MULTIPLIER:
        flag = "heavy"
    elif planned_credits < baseline * LIGHT_LOAD_MULTIPLIER:
        flag = "light"
    else:
        flag = "balanced"

    return LoadAssessment(
        semester=semester,
        planned_credit_hours=round(planned_credits, 2),
        baseline_credit_hours=round(baseline, 2),
        baseline_is_estimated=baseline_is_estimated,
        course_count=len(courses),
        flag=flag,
    )
