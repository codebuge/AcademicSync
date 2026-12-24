"""
API surface for the AI Academic Planning & GPA Prediction module (TRD section 5).

Every route is scoped to the requesting student: queries filter on
student_id == current_user.id and a row belonging to someone else returns 404,
never that row. This is the same ownership model `marks` already uses; the
cross-student isolation tests exercise it directly.
"""
import csv
import io
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.endpoints import _on_marks_changed as on_marks_changed
from app.core.config import settings
from app.db.models import Mark, User
from app.db.session import get_db
from app.models.schemas import (
    CoachAdviceRequest, CoachAdviceResponse, CourseImpactResponse,
    DashboardSummaryResponse, GoalCreate, GoalResponse, GpaTrendPoint,
    GpaHistoryComparisonResponse, MarkResponse, PlannedCourseComplete, SemesterComparison,
    LoadAssessmentResponse, NotificationResponse, PlannedCourseCreate,
    PlannedCourseResponse, PlannedCourseUpdate, ProjectionScenariosResponse,
    RecommendationResponse, SavedPlanCreate, SavedPlanResponse,
    SimulateRequest, SimulationResponse,
)
from app.services import cache, coach, notification_engine, semester_planner, simulator
from app.services.auth import get_current_user
from app.services.calculations import (
    calculate_cgpa, calculate_gpa, compute_course_impact, is_excluded_grade,
    order_semesters, resolve_retakes, score_to_letter_grade_default,
)
from app.services.goal_advisor import (
    GoalValidationError, create_goal, eligible_marks, get_goal,
    get_projection_scenarios, latest_goal, list_goals, scale_rows_for,
)
from app.services.recommendation_engine import get_recommendations
from app.services.semester_planner import PlannerValidationError
from app.services.simulator import SimulationError

router = APIRouter()


# --- Performance analysis ---------------------------------------------------

@router.get("/analysis/course-impact", response_model=List[CourseImpactResponse])
def get_course_impact(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Courses ranked by how much each costs the student's CGPA, worst first.

    Reads verified/locked marks only. Excluded grade codes (I/P/NP/W) and
    out-of-range scores are left out rather than scored as zeros.
    """
    def compute():
        scale_rows = scale_rows_for(db, current_user.id)
        return compute_course_impact(
            eligible_marks(db, current_user.id), scale_rows, strict=False
        )

    return cache.cached_or_compute(cache.key_impact(current_user.id), compute)


# --- Goals ------------------------------------------------------------------

@router.post("/goals", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_academic_goal(
    payload: GoalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        goal = create_goal(
            db=db,
            student_id=current_user.id,
            target_gpa=payload.target_gpa,
            target_type=payload.target_type,
            target_semester=payload.target_semester,
            scale_rows=scale_rows_for(db, current_user.id),
        )
    except GoalValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    cache.invalidate_student(current_user.id)
    return goal


@router.get("/goals", response_model=List[GoalResponse])
def get_goals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_goals(db, current_user.id)


@router.get("/goals/{goal_id}", response_model=GoalResponse)
def get_academic_goal(
    goal_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = get_goal(db, current_user.id, goal_id)
    if goal is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    return goal


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_academic_goal(
    goal_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = get_goal(db, current_user.id, goal_id)
    if goal is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    db.delete(goal)
    db.commit()
    cache.invalidate_student(current_user.id)
    return None


@router.post("/goals/{goal_id}/projection", response_model=ProjectionScenariosResponse)
def project_goal(
    goal_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Best / expected / worst projections for a goal.

    Remaining credit hours come from the student's planned courses. With
    nothing planned, has_remaining_courses is False and every scenario
    reports required_avg_grade_points: null.
    """
    goal = get_goal(db, current_user.id, goal_id)
    if goal is None:
        raise HTTPException(status_code=404, detail="Goal not found")

    def compute():
        return get_projection_scenarios(db, current_user.id, goal)

    return cache.cached_or_compute(
        cache.key_projection(current_user.id, goal_id), compute
    )


# --- Planned courses --------------------------------------------------------

@router.get("/planned-courses/load", response_model=LoadAssessmentResponse)
def get_course_load(
    semester: str = Query(..., description="Semester label, e.g. 'Fall 2025'"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    'heavy' / 'balanced' / 'light' for a planned semester, measured against
    the student's own historical average load. baseline_is_estimated is True
    when there's no completed semester to compare with.
    """
    return semester_planner.evaluate_course_load(db, current_user.id, semester)


@router.get("/planned-courses", response_model=List[PlannedCourseResponse])
def get_planned_courses(
    semester: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return semester_planner.list_planned_courses(db, current_user.id, semester)


@router.post(
    "/planned-courses",
    response_model=PlannedCourseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_planned_course(
    payload: PlannedCourseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        course = semester_planner.add_planned_course(
            db=db,
            student_id=current_user.id,
            semester=payload.semester,
            course_name=payload.course_name,
            credit_hours=payload.credit_hours,
            expected_grade_min=payload.expected_grade_min,
            expected_grade_max=payload.expected_grade_max,
        )
    except PlannerValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Remaining credit hours just changed, so every projection is stale.
    cache.invalidate_student(current_user.id)
    return course


@router.patch("/planned-courses/{course_id}", response_model=PlannedCourseResponse)
def patch_planned_course(
    course_id: str,
    payload: PlannedCourseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        course = semester_planner.update_planned_course(
            db, current_user.id, course_id, **payload.model_dump(exclude_unset=True)
        )
    except PlannerValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if course is None:
        raise HTTPException(status_code=404, detail="Planned course not found")

    cache.invalidate_student(current_user.id)
    return course


@router.post(
    "/planned-courses/{course_id}/complete",
    response_model=MarkResponse,
    status_code=status.HTTP_201_CREATED,
)
def complete_planned_course(
    course_id: str,
    payload: PlannedCourseComplete,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Turn a finished planned course into a real mark.
    """
    try:
        mark = semester_planner.complete_planned_course(db, current_user.id, course_id, payload.score)
    except PlannerValidationError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if mark is None:
        raise HTTPException(status_code=404, detail="Planned course not found")

    on_marks_changed(db, current_user)
    return mark


@router.delete("/planned-courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_planned_course(
    course_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not semester_planner.delete_planned_course(db, current_user.id, course_id):
        raise HTTPException(status_code=404, detail="Planned course not found")
    cache.invalidate_student(current_user.id)
    return None


# --- Simulator --------------------------------------------------------------

@router.post("/simulate", response_model=SimulationResponse)
def run_simulation(
    payload: SimulateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Projects CGPA under hypothetical grades. Writes nothing — not to `marks`,
    not to `saved_plans`. Save explicitly via POST /plans.
    """
    try:
        return simulator.simulate(db, current_user.id, payload.hypothetical_grades)
    except SimulationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/plans", response_model=SavedPlanResponse, status_code=status.HTTP_201_CREATED)
def create_saved_plan(
    payload: SavedPlanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return simulator.save_plan(
            db, current_user.id, payload.name, payload.hypothetical_grades
        )
    except SimulationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/plans", response_model=List[SavedPlanResponse])
def get_saved_plans(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return simulator.list_plans(db, current_user.id)


@router.get("/plans/{plan_id}", response_model=SavedPlanResponse)
def get_saved_plan(
    plan_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    plan = simulator.get_plan(db, current_user.id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan


@router.delete("/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_plan(
    plan_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not simulator.delete_plan(db, current_user.id, plan_id):
        raise HTTPException(status_code=404, detail="Plan not found")
    return None


# --- Notifications ----------------------------------------------------------

@router.get("/notifications", response_model=List[NotificationResponse])
def get_notifications(
    unread_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    The student's notification feed.

    Due notifications are generated here rather than by a scheduler (see
    notification_engine's module docstring). The generation pass is
    idempotent, so refreshing the feed never duplicates an alert.
    """
    notification_engine.refresh_due_notifications(db, current_user)
    return notification_engine.list_notifications(db, current_user.id, unread_only)


@router.patch("/notifications/{notification_id}/read", response_model=NotificationResponse)
def read_notification(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    note = notification_engine.mark_read(db, current_user.id, notification_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return note


# --- Recommendations & coach ------------------------------------------------

@router.get("/recommendations", response_model=List[RecommendationResponse])
def get_smart_recommendations(
    goal_id: Optional[str] = None,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = get_goal(db, current_user.id, goal_id) if goal_id else latest_goal(db, current_user.id)
    return get_recommendations(db, current_user.id, goal, limit=limit)


@router.post("/coach/advice", response_model=CoachAdviceResponse)
def get_coach_advice(
    payload: CoachAdviceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Natural-language coaching over the engine's own numbers.

    The prompt is assembled server-side from this student's data only — the
    request body carries a goal id and nothing else, so no caller-supplied
    "context" can reach the model.

    Fails closed: if the numeric-validation gate rejects the model's reply
    twice, the response carries source_validated: false with an empty advice
    list, and the structured recommendations are returned regardless. The
    student never sees an unvalidated number.
    """
    goal = None
    if payload.goal_id:
        goal = get_goal(db, current_user.id, payload.goal_id)
        if goal is None:
            raise HTTPException(status_code=404, detail="Goal not found")
    else:
        goal = latest_goal(db, current_user.id)

    recommendations = get_recommendations(db, current_user.id, goal)
    scenarios = get_projection_scenarios(db, current_user.id, goal) if goal else None

    result = coach.generate_advice(recommendations, scenarios)
    return CoachAdviceResponse(
        advice=result["advice"],
        source_validated=result["source_validated"],
        reason=result["reason"],
        recommendations=recommendations,
    )


# --- Dashboard --------------------------------------------------------------

def _build_gpa_trend(db: Session, student_id: str, scale_rows) -> List[GpaTrendPoint]:
    """Per-semester GPA plus the running cumulative GPA after each one."""
    marks = eligible_marks(db, student_id)
    if not marks:
        return []

    by_semester = {}
    for m in marks:
        by_semester.setdefault(m.semester, []).append(m)

    trend: List[GpaTrendPoint] = []
    running: List[Mark] = []
    for semester in order_semesters(marks):
        semester_marks = by_semester[semester]
        running.extend(semester_marks)
        credits = sum(
            (m.credit_hours or 0.0) for m in semester_marks
            if not is_excluded_grade(getattr(m, "letter_grade", None))
        )
        trend.append(GpaTrendPoint(
            semester=semester,
            gpa=calculate_gpa(semester_marks, scale_rows, strict=False),
            cumulative_gpa=calculate_cgpa(list(running), scale_rows, strict=False),
            credit_hours=round(credits, 2),
        ))
    return trend


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Everything the dashboard renders in one round trip: current CGPA, the
    active goal and its scenarios, the GPA trend line, top recommendations
    and the unread notification count.

    Cached per student and invalidated whenever a mark or planned course
    changes, so a newly verified grade shows up on the next load without a
    manual cache clear.
    """
    def compute():
        scale_rows = scale_rows_for(db, current_user.id)
        marks = eligible_marks(db, current_user.id)
        cgpa = calculate_cgpa(marks, scale_rows, strict=False)
        total_credits = sum(
            (m.credit_hours or 0.0) for m in marks
            if not is_excluded_grade(getattr(m, "letter_grade", None))
        )

        goal = latest_goal(db, current_user.id)
        scenarios = get_projection_scenarios(db, current_user.id, goal) if goal else None

        progress = None
        projected = None
        if goal is not None and scenarios is not None:
            projected = scenarios["expected_case"]["projected_gpa"]
            if goal.target_gpa > 0:
                # Capped at 100: a student past their target is at goal, not
                # at 118% of it.
                progress = round(min(100.0, (cgpa / goal.target_gpa) * 100.0), 1)

        return {
            "current_cgpa": cgpa,
            "total_credit_hours": round(total_credits, 2),
            "completed_semesters": len({m.semester for m in marks}),
            "target_gpa": goal.target_gpa if goal else None,
            "goal_id": goal.id if goal else None,
            "projected_graduation_gpa": projected,
            "goal_progress_percent": progress,
            "scenarios": scenarios,
            "gpa_trend": [p.model_dump() for p in _build_gpa_trend(db, current_user.id, scale_rows)],
            "top_recommendations": get_recommendations(db, current_user.id, goal, limit=3),
            "unread_notifications": notification_engine.unread_count(db, current_user.id),
        }

    return cache.cached_or_compute(cache.key_dashboard(current_user.id), compute)


# --- Semester comparison (backlog Tier 1 #3) --------------------------------

def _grade_distribution(marks, scale_rows) -> dict:
    """
    Counts courses per letter grade.

    Uses the stored letter_grade when present (it is what the student was
    actually awarded) and falls back to the band the score lands in.
    Excluded codes (I/P/NP/W) are counted under their own label rather than
    being dropped — a semester with three withdrawals is information, even
    though none of it reaches the GPA.
    """
    counts: dict = {}
    for m in marks:
        letter = (getattr(m, "letter_grade", None) or "").strip().upper()
        if not letter:
            letter = score_to_letter_grade_default(m.score)
        counts[letter] = counts.get(letter, 0) + 1
    return counts


@router.get("/gpa/history", response_model=GpaHistoryComparisonResponse)
def get_semester_comparison(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Per-semester GPA, credit hours and grade distribution, plus the running
    cumulative GPA after each semester — everything the comparison view
    charts in one request.

    Reads verified/locked marks only, oldest semester first. An account with no graded marks returns empty lists and zeroes, not an
    error.
    """
    scale_rows = scale_rows_for(db, current_user.id)
    marks = eligible_marks(db, current_user.id)

    if not marks:
        return GpaHistoryComparisonResponse(
            semesters=[], overall_cgpa=0.0, total_credit_hours=0.0,
            grade_distribution={},
        )

    by_semester = {}
    for m in marks:
        by_semester.setdefault(m.semester, []).append(m)

    semesters = []
    running = []
    for semester in order_semesters(marks):
        semester_marks = by_semester[semester]
        running.extend(semester_marks)
        credits = sum(
            (m.credit_hours or 0.0) for m in semester_marks
            if not is_excluded_grade(getattr(m, "letter_grade", None))
        )
        semesters.append(SemesterComparison(
            semester=semester,
            gpa=calculate_gpa(semester_marks, scale_rows, strict=False),
            cumulative_gpa=calculate_cgpa(list(running), scale_rows, strict=False),
            credit_hours=round(credits, 2),
            course_count=len(semester_marks),
            grade_distribution=_grade_distribution(semester_marks, scale_rows),
        ))

    total_credits = sum(
        (m.credit_hours or 0.0) for m in marks
        if not is_excluded_grade(getattr(m, "letter_grade", None))
    )

    return GpaHistoryComparisonResponse(
        semesters=semesters,
        overall_cgpa=calculate_cgpa(marks, scale_rows, strict=False),
        total_credit_hours=round(total_credits, 2),
        grade_distribution=_grade_distribution(marks, scale_rows),
    )


# --- Export (backlog Tier 2 #6 + Tier 5 #14) --------------------------------

@router.get("/export")
def export_academic_record(
    format: str = Query("json", pattern="^(csv|json)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    The student's academic record as JSON or CSV.

    Verified and locked marks only — draft and pending-verification entries are
    the student's working notes, and a record that mixes them with confirmed
    grades is not one they can hand to anyone. Attempts superseded by a retake
    are dropped too, so the export's credit hours and GPA match what the app
    shows.

    csv.writer builds the CSV: it quotes and escapes course names containing
    commas or quotes, which string joining would corrupt.
    """
    scale_rows = scale_rows_for(db, current_user.id)
    marks = resolve_retakes(
        eligible_marks(db, current_user.id), scale_rows, settings.RETAKE_POLICY
    )
    marks.sort(key=lambda m: (m.semester or "", m.course_name or ""))

    cgpa = calculate_cgpa(marks, scale_rows, strict=False)
    total_credits = sum(
        (m.credit_hours or 0.0) for m in marks
        if not is_excluded_grade(getattr(m, "letter_grade", None))
    )

    rows = [
        {
            "semester": m.semester,
            "course_name": m.course_name,
            "credit_hours": m.credit_hours,
            "score": m.score,
            "letter_grade": m.letter_grade or "",
            "status": m.status,
            "source": m.source,
            "counts_toward_gpa": not is_excluded_grade(m.letter_grade),
        }
        for m in marks
    ]

    filename = "academicsync-record-" + datetime.utcnow().strftime("%Y%m%d")

    if format == "json":
        return JSONResponse(content={
            "student_id": current_user.id,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "cgpa": cgpa,
            "total_credit_hours": round(total_credits, 2),
            "course_count": len(rows),
            "courses": rows,
        }, headers={
            "Content-Disposition": 'attachment; filename="' + filename + '.json"',
        })

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()) if rows else [
        "semester", "course_name", "credit_hours", "score",
        "letter_grade", "status", "source", "counts_toward_gpa",
    ])
    writer.writeheader()
    writer.writerows(rows)
    # Summary as a trailing comment line: a spreadsheet shows it, and a parser
    # reading the header row is unaffected.
    buffer.write("\n# CGPA," + str(cgpa) + ",Total credit hours," + str(round(total_credits, 2)) + "\n")

    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="' + filename + '.csv"'},
    )
