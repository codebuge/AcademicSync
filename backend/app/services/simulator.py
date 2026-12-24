"""
What-if simulator: stateless GPA projection over hypothetical grades.

Hard guarantee (rule.md section 5, phase.md Phase 2 acceptance): simulating
NEVER touches the `marks` table. This module has no write path to it — the
only rows it can create are saved_plans, and only when the student explicitly
saves one.
"""
from typing import Any, Dict, List, Optional, TypedDict

from sqlalchemy.orm import Session

from app.db.models import PlannedCourse, SavedPlan
from app.services.calculations import (
    UnknownGradeError,
    _max_grade_points,
    calculate_cgpa,
    letter_to_grade_points,
)
from app.services.goal_advisor import (
    completed_credit_hours,
    eligible_marks,
    scale_rows_for,
)


class SimulationError(ValueError):
    """Raised for invalid simulation input. Callers map this to HTTP 422."""


class SimulatedCourse(TypedDict):
    planned_course_id: str
    course_name: str
    credit_hours: float
    hypothetical_grade: str
    grade_points: float


class SimulationResult(TypedDict):
    current_gpa: float
    projected_gpa: float
    delta_from_current: float
    simulated_credit_hours: float
    courses: List[SimulatedCourse]
    ignored_course_ids: List[str]


def simulate(
    db: Session,
    student_id: str,
    hypothetical_grades: Dict[str, str],
) -> SimulationResult:
    """
    Projects CGPA if the student earned `hypothetical_grades` in their planned
    courses. Keys are planned_course ids, values are letter grades.

    Exclusions and edge cases:
      - Only the requesting student's own planned courses are read; ids
        belonging to anyone else are reported in ignored_course_ids and never
        contribute, so another student's course load can't leak in.
      - An excluded grade code (I/P/NP/W) is rejected — you cannot simulate a
        grade that carries no grade points.
      - An unrecognised grade raises SimulationError rather than being scored
        as 0.0.
      - An empty map returns current GPA with a 0.0 delta, not an error.

    No database write occurs.
    """
    if hypothetical_grades is None:
        hypothetical_grades = {}

    scale_rows = scale_rows_for(db, student_id)
    marks = eligible_marks(db, student_id)
    current_gpa = calculate_cgpa(marks, scale_rows, strict=False)
    completed = completed_credit_hours(marks, scale_rows)
    max_gpa = _max_grade_points(scale_rows)

    owned: Dict[str, PlannedCourse] = {}
    if hypothetical_grades:
        rows = db.query(PlannedCourse).filter(
            PlannedCourse.student_id == student_id,
            PlannedCourse.id.in_(list(hypothetical_grades.keys())),
        ).all()
        owned = {c.id: c for c in rows}

    courses: List[SimulatedCourse] = []
    ignored: List[str] = []
    sim_points = 0.0
    sim_credits = 0.0

    for course_id, grade in hypothetical_grades.items():
        course = owned.get(course_id)
        if course is None:
            ignored.append(course_id)
            continue

        try:
            points = letter_to_grade_points(str(grade), scale_rows)
        except UnknownGradeError:
            raise SimulationError(
                "'" + str(grade) + "' is not a recognised grade for course " + course.course_name
            )
        if points is None:
            raise SimulationError(
                "Cannot simulate an excluded grade code (I/P/NP/W) for course "
                + course.course_name + " — it carries no grade points"
            )

        points = min(float(points), max_gpa)
        credits = course.credit_hours or 0.0
        sim_points += points * credits
        sim_credits += credits
        courses.append(SimulatedCourse(
            planned_course_id=course.id,
            course_name=course.course_name,
            credit_hours=float(credits),
            hypothetical_grade=str(grade).strip().upper(),
            grade_points=round(points, 2),
        ))

    total_credits = completed + sim_credits
    if total_credits > 0:
        projected = (current_gpa * completed + sim_points) / total_credits
    else:
        projected = current_gpa

    return SimulationResult(
        current_gpa=round(current_gpa, 2),
        projected_gpa=round(projected, 2),
        delta_from_current=round(projected - current_gpa, 2),
        simulated_credit_hours=round(sim_credits, 2),
        courses=courses,
        ignored_course_ids=ignored,
    )


def save_plan(
    db: Session,
    student_id: str,
    name: str,
    hypothetical_grades: Dict[str, str],
) -> SavedPlan:
    """
    Persists a simulated scenario so two plans can be compared side by side.

    Stores the scenario map and the projected GPA it produced. The GPA is
    recomputed through simulate() rather than accepted from the client, so a
    saved plan can never carry a number the engine didn't produce.
    """
    if not (name or "").strip():
        raise SimulationError("Plan name is required")

    result = simulate(db, student_id, hypothetical_grades)

    plan = SavedPlan(
        student_id=student_id,
        name=name.strip(),
        scenario=hypothetical_grades or {},
        projected_gpa=result["projected_gpa"],
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def get_plan(db: Session, student_id: str, plan_id: str) -> Optional[SavedPlan]:
    """Scoped to its owner — another student's id returns None."""
    return db.query(SavedPlan).filter(
        SavedPlan.id == plan_id,
        SavedPlan.student_id == student_id,
    ).first()


def list_plans(db: Session, student_id: str) -> List[SavedPlan]:
    return db.query(SavedPlan).filter(
        SavedPlan.student_id == student_id
    ).order_by(SavedPlan.created_at.desc()).all()


def delete_plan(db: Session, student_id: str, plan_id: str) -> bool:
    plan = get_plan(db, student_id, plan_id)
    if plan is None:
        return False
    db.delete(plan)
    db.commit()
    return True
