"""
Goal persistence and best/expected/worst projection scenarios.

Every number this module returns comes out of calculations.get_cgpa_projection
— the three scenarios are the SAME function called three times with different
grade-point assumptions, not three parallel formulas that could drift
(architecture.md section 2.2, rule.md section 1).
"""
from typing import Any, List, Optional, Tuple, TypedDict

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import AcademicGoal, GradingScaleRow, Mark, PlannedCourse
from app.services.calculations import (
    GPA_ELIGIBLE_STATUSES,
    ScoreOutOfRangeError,
    _max_grade_points,
    calculate_cgpa,
    calculate_gpa,
    get_cgpa_projection,
    is_excluded_grade,
    resolve_retakes,
    score_to_gpa,
)

VALID_TARGET_TYPES = ("semester", "cumulative")

# Worst case assumes the minimum passing grade rather than 0.0 — a student
# who fails every remaining course isn't a planning scenario. Configurable so
# an institution with a different pass floor changes one constant.
WORST_CASE_GRADE_POINTS = 2.0


class ScenarioResult(TypedDict):
    achievable: bool
    already_exceeded: bool
    required_avg_grade_points: Optional[float]
    projected_gpa: float
    assumed_grade_points: float


class ProjectionScenarios(TypedDict):
    current_gpa: float
    target_gpa: float
    completed_credit_hours: float
    remaining_credit_hours: float
    has_remaining_courses: bool
    best_case: ScenarioResult
    expected_case: ScenarioResult
    worst_case: ScenarioResult


class GoalValidationError(ValueError):
    """Raised when a goal's inputs are invalid. Callers map this to HTTP 422."""


# --- data access helpers ----------------------------------------------------

def eligible_marks(db: Session, student_id: str, semester: Optional[str] = None) -> List[Mark]:
    """Verified/locked marks only — draft and pending never enter a projection."""
    q = db.query(Mark).filter(Mark.student_id == student_id)
    if semester:
        q = q.filter(Mark.semester == semester)
    return [m for m in q.all() if (m.status or "").lower() in GPA_ELIGIBLE_STATUSES]


def scale_rows_for(db: Session, student_id: str) -> List[GradingScaleRow]:
    return db.query(GradingScaleRow).filter(GradingScaleRow.user_id == student_id).all()


def get_remaining_credit_hours(
    db: Session,
    student_id: str,
    semester: Optional[str] = None,
) -> float:
    """
    Credit hours the student still has to earn, read from planned_courses.

    Returns 0.0 when nothing is planned. Callers must treat 0.0 as "no
    remaining courses" and say so, rather than substituting the old hardcoded
    15.0-credits-per-semester assumption (phase.md Phase 0 item 3). Only
    courses with status 'planned' count; dropped and already-converted ones
    do not.
    """
    q = db.query(PlannedCourse).filter(
        PlannedCourse.student_id == student_id,
        PlannedCourse.status == "planned",
    )
    if semester:
        q = q.filter(PlannedCourse.semester == semester)

    return float(sum(p.credit_hours or 0.0 for p in q.all()))


def historical_average_grade_points(
    marks: List[Any],
    scale_rows: List[Any] = None,
) -> Optional[float]:
    """
    The student's own credit-weighted average grade points so far — the basis
    for the expected-case scenario.

    Excludes I/P/NP/W/FRZ grades, out-of-range scores and replaced attempts. Returns None when
    there is no history to average (a first-semester student), so callers
    pick an explicit fallback rather than treating "no data" as 0.0.
    """
    total_points = 0.0
    total_credits = 0.0
    for m in resolve_retakes(marks, scale_rows, settings.RETAKE_POLICY):
        if (getattr(m, "status", "") or "").lower() not in GPA_ELIGIBLE_STATUSES:
            continue
        if is_excluded_grade(getattr(m, "letter_grade", None)):
            continue
        try:
            gp = score_to_gpa(m.score, scale_rows or [])
        except ScoreOutOfRangeError:
            continue
        if gp is None:
            continue
        credits = getattr(m, "credit_hours", 0.0) or 0.0
        if credits <= 0:
            continue
        total_points += gp * credits
        total_credits += credits

    if total_credits <= 0:
        return None
    return round(total_points / total_credits, 4)


def completed_credit_hours(marks: List[Any], scale_rows: List[Any] = None) -> float:
    """
    Credit hours behind the GPA of these (verified/locked) marks: excluded
    codes carry none, and a retaken course counts once, as in calculate_gpa.
    """
    total = 0.0
    for m in resolve_retakes(marks, scale_rows, settings.RETAKE_POLICY):
        if is_excluded_grade(getattr(m, "letter_grade", None)):
            continue
        total += getattr(m, "credit_hours", 0.0) or 0.0
    return total


# --- goal CRUD --------------------------------------------------------------

def create_goal(
    db: Session,
    student_id: str,
    target_gpa: float,
    target_type: str,
    target_semester: Optional[str] = None,
    scale_rows: List[Any] = None,
) -> AcademicGoal:
    """
    Persists a target GPA for a student.

    Raises GoalValidationError for a target_type outside
    ('semester','cumulative'), a target_gpa outside (0, scale maximum], or a
    'semester' goal with no target_semester — there would be nothing to
    project against.
    """
    if target_type not in VALID_TARGET_TYPES:
        raise GoalValidationError(
            "target_type must be one of " + str(VALID_TARGET_TYPES)
        )

    max_gpa = _max_grade_points(scale_rows)
    if target_gpa is None or target_gpa <= 0 or target_gpa > max_gpa:
        raise GoalValidationError(
            "target_gpa must be greater than 0 and at most " + str(max_gpa)
        )

    if target_type == "semester" and not target_semester:
        raise GoalValidationError("A semester goal requires target_semester")

    goal = AcademicGoal(
        student_id=student_id,
        target_gpa=float(target_gpa),
        target_type=target_type,
        target_semester=target_semester,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


def get_goal(db: Session, student_id: str, goal_id: str) -> Optional[AcademicGoal]:
    """Fetches a goal scoped to its owner. Another student's id returns None."""
    return db.query(AcademicGoal).filter(
        AcademicGoal.id == goal_id,
        AcademicGoal.student_id == student_id,
    ).first()


def list_goals(db: Session, student_id: str) -> List[AcademicGoal]:
    return db.query(AcademicGoal).filter(
        AcademicGoal.student_id == student_id
    ).order_by(AcademicGoal.created_at.desc()).all()


def latest_goal(db: Session, student_id: str) -> Optional[AcademicGoal]:
    goals = list_goals(db, student_id)
    return goals[0] if goals else None


# --- projection -------------------------------------------------------------

def build_scenario(
    target_gpa: float,
    current_gpa: float,
    completed_credits: float,
    remaining_credits: float,
    assumed_grade_points: float,
    scale_rows: List[Any] = None,
) -> ScenarioResult:
    """
    One scenario = one call to get_cgpa_projection, plus the GPA the student
    lands on if `assumed_grade_points` holds across every remaining credit.

    With remaining_credits == 0, get_cgpa_projection returns
    required_avg_grade_points=None and achievability collapses to "did you
    already hit it" — no divide-by-zero, no silent default.
    """
    proj = get_cgpa_projection(
        target_cgpa=target_gpa,
        # remaining_semesters only gates the "nothing left to earn" branch;
        # remaining_credits is what the arithmetic actually uses.
        remaining_semesters=1 if remaining_credits > 0 else 0,
        current_cgpa=current_gpa,
        completed_credits=completed_credits,
        scale_rows=scale_rows,
        remaining_credits=remaining_credits,
    )

    total_credits = completed_credits + remaining_credits
    if total_credits > 0:
        projected = (
            current_gpa * completed_credits + assumed_grade_points * remaining_credits
        ) / total_credits
    else:
        projected = current_gpa

    return ScenarioResult(
        achievable=bool(proj["achievable"]),
        already_exceeded=bool(proj["already_exceeded"]),
        required_avg_grade_points=proj["required_gpa"],
        projected_gpa=round(projected, 2),
        assumed_grade_points=round(assumed_grade_points, 2),
    )


def get_projection_scenarios(
    db: Session,
    student_id: str,
    goal: AcademicGoal,
    extra_credit_hours: float = 0.0,
    override_expected_points: Optional[float] = None,
) -> ProjectionScenarios:
    """
    Best / expected / worst projections for a goal.

      best_case     -> the scale maximum across all remaining credit hours
      expected_case -> the student's own historical average grade points
      worst_case    -> WORST_CASE_GRADE_POINTS (minimum passing)

    Remaining credit hours are read from planned_courses, never hardcoded.
    When nothing is planned, remaining is 0, has_remaining_courses is False
    and every scenario reports required_avg_grade_points=None.

    extra_credit_hours / override_expected_points let the simulator push
    hypothetical coursework through this same function rather than
    reimplementing the arithmetic.
    """
    scale_rows = scale_rows_for(db, student_id)
    semester = goal.target_semester if goal.target_type == "semester" else None

    marks = eligible_marks(db, student_id, semester)
    if goal.target_type == "semester":
        current_gpa = calculate_gpa(marks, scale_rows, strict=False)
    else:
        current_gpa = calculate_cgpa(marks, scale_rows, strict=False)

    completed = completed_credit_hours(marks, scale_rows)
    remaining = get_remaining_credit_hours(db, student_id, semester)
    remaining += max(0.0, extra_credit_hours)

    max_gpa = _max_grade_points(scale_rows)
    historical = historical_average_grade_points(
        eligible_marks(db, student_id), scale_rows
    )
    # No history to average (first semester): fall back to the student's own
    # stated target, which is their expectation — never 0.0.
    expected_points = historical if historical is not None else min(goal.target_gpa, max_gpa)
    if override_expected_points is not None:
        expected_points = override_expected_points

    return ProjectionScenarios(
        current_gpa=round(current_gpa, 2),
        target_gpa=round(float(goal.target_gpa), 2),
        completed_credit_hours=round(completed, 2),
        remaining_credit_hours=round(remaining, 2),
        has_remaining_courses=remaining > 0,
        best_case=build_scenario(
            goal.target_gpa, current_gpa, completed, remaining, max_gpa, scale_rows,
        ),
        expected_case=build_scenario(
            goal.target_gpa, current_gpa, completed, remaining,
            min(expected_points, max_gpa), scale_rows,
        ),
        worst_case=build_scenario(
            goal.target_gpa, current_gpa, completed, remaining,
            min(WORST_CASE_GRADE_POINTS, max_gpa), scale_rows,
        ),
    )
