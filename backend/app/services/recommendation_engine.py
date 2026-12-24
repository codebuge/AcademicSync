"""
Structured, priority-ranked recommendations.

Output is numbers and course metadata only — never prose. Turning these into
sentences is coach.py's job, and coach.py may only restate what appears here
(rule.md section 1).
"""
from typing import Any, List, Optional, TypedDict

from sqlalchemy.orm import Session

from app.db.models import AcademicGoal
from app.services.calculations import _max_grade_points, compute_course_impact
from app.services.goal_advisor import (
    eligible_marks,
    get_projection_scenarios,
    scale_rows_for,
)

DEFAULT_RECOMMENDATION_LIMIT = 5


class Recommendation(TypedDict):
    course_id: str
    course_name: str
    semester: str
    priority_rank: int
    credit_hours: float
    current_grade_points: float
    current_letter_grade: str
    max_grade_points: float
    points_needed_for_goal: Optional[float]
    gpa_delta_if_improved: float


def get_recommendations(
    db: Session,
    student_id: str,
    goal: Optional[AcademicGoal] = None,
    limit: int = DEFAULT_RECOMMENDATION_LIMIT,
) -> List[Recommendation]:
    """
    Ranks the courses worth attention, highest GPA cost first.

    gpa_delta_if_improved is the CGPA gain from lifting that one course to the
    top of the scale — identical to its impact score, since both are
    credit_hours * (max_gpa - grade_points) / total_credit_hours. One number,
    one definition.

    points_needed_for_goal is the gap between the course's current grade
    points and what the expected-case scenario says the student needs on
    average from here. It is None when no goal is set, when the goal is
    already exceeded, or when there are no remaining courses to require
    anything of — never 0.0 standing in for "not applicable"
    (rule.md section 3).

    Courses already at the scale maximum are excluded: there is nothing to
    recommend improving. Returns at most `limit` entries; an empty list when
    the student has no eligible marks.
    """
    scale_rows = scale_rows_for(db, student_id)
    marks = eligible_marks(db, student_id)
    impacts = compute_course_impact(marks, scale_rows, strict=False)
    max_gpa = _max_grade_points(scale_rows)

    required_points: Optional[float] = None
    if goal is not None:
        scenarios = get_projection_scenarios(db, student_id, goal)
        expected = scenarios["expected_case"]
        if (
            scenarios["has_remaining_courses"]
            and not expected["already_exceeded"]
            and expected["required_avg_grade_points"] is not None
        ):
            required_points = expected["required_avg_grade_points"]

    recommendations: List[Recommendation] = []
    for impact in impacts:
        if impact["grade_points"] >= max_gpa:
            continue

        needed: Optional[float] = None
        if required_points is not None:
            gap = required_points - impact["grade_points"]
            # Only surface a gap that means "do better here". A course
            # already above the required average isn't a gap of 0.
            if gap > 0:
                needed = round(gap, 2)

        recommendations.append(Recommendation(
            course_id=impact["course_id"],
            course_name=impact["course_name"],
            semester=impact["semester"],
            priority_rank=len(recommendations) + 1,
            credit_hours=impact["credit_hours"],
            current_grade_points=impact["grade_points"],
            current_letter_grade=impact["letter_grade"],
            max_grade_points=max_gpa,
            points_needed_for_goal=needed,
            gpa_delta_if_improved=impact["impact_score"],
        ))

        if len(recommendations) >= limit:
            break

    return recommendations
