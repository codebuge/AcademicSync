"""
Notification generation: lifecycle reminders and goal/milestone alerts.

DEVIATION from architecture.md section 4 (pg_cron + polled worker) and the
TRD's APScheduler alternative, both of which need infrastructure this repo
does not have: there are no SQL migrations (the schema is built by
Base.metadata.create_all), no job_queue table, and Railway runs a single
uvicorn process with no worker.

Instead, due notifications are computed on read — refresh_due_notifications()
runs when the student fetches their feed, and again on the event path when a
mark reaches `verified`. Properties this buys:

  - No scheduler to miss a firing, and nothing to restore after a redeploy.
  - Idempotent by construction: every insert is guarded by the
    UNIQUE(student_id, type, dedupe_key) constraint on `notifications`, so
    re-running a check is a no-op rather than a duplicate alert
    (rule.md section 8).
  - Every payload carries the numbers that triggered it, so "why did I get
    this?" is answerable later.

Students who turn on email reminders also get the same checks from the scheduled
command in app/send_reminders.py, so they hear about them without opening the app.
"""
import logging
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AcademicGoal, Mark, Notification, PlannedCourse, User
from app.core.config import settings
from app.services.calculations import (
    GPA_ELIGIBLE_STATUSES, calculate_cgpa, is_excluded_grade,
)
from app.services.goal_advisor import (
    eligible_marks,
    get_projection_scenarios,
    list_goals,
    scale_rows_for,
)

logger = logging.getLogger(__name__)

NOTIFICATION_TYPES = (
    "add_courses_reminder",
    "enter_grades_reminder",
    "falling_behind_target",
    "milestone_reached",
    "target_at_risk",
    "academic_probation_warning",
    "honors_eligible",
    "due_soon",
)

# CGPA thresholds worth congratulating. Each fires once per student, ever —
# the dedupe key is the milestone value itself.
CGPA_MILESTONES = (2.0, 2.5, 3.0, 3.5, 3.7, 4.0)

# A dated exam or assignment gets one reminder from 3 days before and one from the day before.
DUE_REMINDER_DAYS = (1, 3)


def _create_if_new(
    db: Session,
    student_id: str,
    type_: str,
    dedupe_key: str,
    payload: Dict[str, Any],
) -> Optional[Notification]:
    """
    Inserts a notification unless one with the same (student, type, key)
    already exists.

    The uniqueness guarantee is the database constraint, not this check — the
    pre-check just avoids the common case of a pointless INSERT. The insert
    runs inside a SAVEPOINT so losing the race only rolls back this one row,
    leaving any other work in the caller's transaction intact.
    """
    existing = db.query(Notification).filter(
        Notification.student_id == student_id,
        Notification.type == type_,
        Notification.dedupe_key == dedupe_key,
    ).first()
    if existing is not None:
        return None

    note = Notification(
        student_id=student_id,
        type=type_,
        dedupe_key=dedupe_key,
        payload=payload,
    )
    try:
        with db.begin_nested():
            db.add(note)
        db.commit()
        db.refresh(note)
        return note
    except IntegrityError:
        # Another request inserted the same notification first. That is the
        # constraint doing its job, not an error worth surfacing.
        db.rollback()
        return None


def _check_course_reminders(db: Session, user: User) -> List[Notification]:
    """
    Lifecycle reminders driven by what the student's data is missing:

      add_courses_reminder  -> no planned courses at all, so there is nothing
        to project a future GPA from. Deduped per current_semester, so the
        student gets one nudge per semester they advance into, not one per
        page load.
      enter_grades_reminder -> a semester has planned courses but no
        verified/locked marks yet, i.e. exam period has come and gone without
        grades being entered. Deduped per semester.
    """
    created: List[Notification] = []

    planned = db.query(PlannedCourse).filter(
        PlannedCourse.student_id == user.id,
        PlannedCourse.status == "planned",
    ).all()

    if not planned:
        note = _create_if_new(
            db, user.id, "add_courses_reminder",
            dedupe_key="semester-" + str(user.current_semester),
            payload={
                "reason": "no_planned_courses",
                "current_semester": user.current_semester,
                "message": "Add the courses you're planning to take so your GPA projections have something to work from.",
            },
        )
        if note:
            created.append(note)
        return created

    marks = db.query(Mark).filter(Mark.student_id == user.id).all()
    graded_semesters = {
        m.semester for m in marks
        if (m.status or "").lower() in GPA_ELIGIBLE_STATUSES
    }

    for semester in sorted({c.semester for c in planned}):
        if semester in graded_semesters:
            continue
        semester_courses = [c for c in planned if c.semester == semester]
        note = _create_if_new(
            db, user.id, "enter_grades_reminder",
            dedupe_key=semester,
            payload={
                "reason": "planned_courses_without_grades",
                "semester": semester,
                "planned_course_count": len(semester_courses),
                "planned_credit_hours": sum(c.credit_hours or 0.0 for c in semester_courses),
                "message": "Your " + semester + " courses don't have grades yet. Enter them to keep your projections current.",
            },
        )
        if note:
            created.append(note)

    return created


def due_soon(db: Session, user: User) -> Dict[str, Dict[str, Any]]:
    """Reminders that hold right now for ungraded, dated course parts: {dedupe_key: payload}."""
    # shortcut: "today" is the UTC date, so a reminder can start some hours early or
    # late; use the student's own time zone once users have one.
    today = datetime.now(timezone.utc).date()
    reminders: Dict[str, Dict[str, Any]] = {}
    for course in db.query(PlannedCourse).filter(
        PlannedCourse.student_id == user.id, PlannedCourse.status == "planned",
    ):
        for part in course.parts:
            if part.get("score") is not None or not part.get("due"):
                continue
            due = date.fromisoformat(part["due"])
            days_left = (due - today).days
            stage = next((days for days in DUE_REMINDER_DAYS if 0 <= days_left <= days), None)
            if stage is None:
                continue
            reminders[f"{course.id}|{part['name']}|{part['due']}|{stage}"] = {
                "course_id": course.id,
                "due": part["due"],
                # A date, not "in 3 days": the text is read later than it is written.
                "message": f"{course.course_name}: {part['name']} on {due:%A} {due.day} {due:%B}.",
            }
    return reminders


def _check_due_soon(db: Session, user: User) -> List[Notification]:
    current = due_soon(db, user)
    # Graded, moved, deleted or past: the old reminder no longer needs attention.
    for note in db.query(Notification).filter(
        Notification.student_id == user.id, Notification.type == "due_soon", Notification.read_at.is_(None),
    ):
        if note.dedupe_key not in current:
            note.read_at = datetime.now(timezone.utc)
    db.commit()
    created = [_create_if_new(db, user.id, "due_soon", key, payload) for key, payload in current.items()]
    return [note for note in created if note]


def _check_milestones(db: Session, user: User) -> List[Notification]:
    """
    Congratulates the student when their CGPA reaches a new high milestone.

    Only the HIGHEST milestone currently crossed fires, and only if it is
    above every milestone already sent. Two failure modes this avoids:

      - A first grade of 4.0 crossing all six thresholds at once and sending
        six congratulations in a single request.
      - Congratulating a student on "crossing 3.5" when their CGPA has
        actually fallen from 4.0 to 3.6.

    Each milestone still fires at most once ever, enforced by the unique
    constraint on (student_id, type, dedupe_key).
    """
    scale_rows = scale_rows_for(db, user.id)
    marks = eligible_marks(db, user.id)
    if not marks:
        return []

    cgpa = calculate_cgpa(marks, scale_rows, strict=False)

    crossed = [m for m in CGPA_MILESTONES if cgpa >= m]
    if not crossed:
        return []
    highest_crossed = max(crossed)

    already_sent = db.query(Notification).filter(
        Notification.student_id == user.id,
        Notification.type == "milestone_reached",
    ).all()
    highest_sent = 0.0
    for note in already_sent:
        try:
            highest_sent = max(highest_sent, float(note.dedupe_key))
        except (TypeError, ValueError):
            continue

    if highest_crossed <= highest_sent:
        return []

    note = _create_if_new(
        db, user.id, "milestone_reached",
        dedupe_key=str(highest_crossed),
        payload={
            "milestone": highest_crossed,
            "cgpa": cgpa,
            "message": "You've crossed " + str(highest_crossed) + " CGPA. Current CGPA: " + str(cgpa) + ".",
        },
    )
    return [note] if note else []


def _check_academic_standing(
    db: Session,
    user: User,
    probation_cgpa: Optional[float] = None,
    honors_cgpa: Optional[float] = None,
) -> List[Notification]:
    """
    Flags CGPA trending into probation, or crossing into honours territory.

    Runs on the same path as every other check — i.e. right after a mark
    write recomputes the CGPA — so it needs no calculation logic of its own,
    only a comparison against thresholds.

    Thresholds are parameters rather than reads of `settings`, so a future
    per-institution table can supply them without touching this function.

    Dedupe keys include the threshold value: raising the probation bar later
    lets a genuinely new warning through, while re-running against the same
    bar stays a no-op. A student who recovers above probation and dips again
    is not re-warned for the same threshold — the warning already stands.
    """
    if probation_cgpa is None:
        probation_cgpa = settings.PROBATION_CGPA
    if honors_cgpa is None:
        honors_cgpa = settings.HONORS_CGPA

    scale_rows = scale_rows_for(db, user.id)
    marks = eligible_marks(db, user.id)
    if not marks:
        return []

    cgpa = calculate_cgpa(marks, scale_rows, strict=False)
    total_credits = sum(
        (m.credit_hours or 0.0) for m in marks
        if not is_excluded_grade(getattr(m, "letter_grade", None))
    )
    created: List[Notification] = []

    if cgpa < probation_cgpa:
        note = _create_if_new(
            db, user.id, "academic_probation_warning",
            dedupe_key=str(probation_cgpa),
            payload={
                "cgpa": cgpa,
                "probation_cgpa": probation_cgpa,
                "total_credit_hours": round(total_credits, 2),
                "message": (
                    "Your CGPA is " + str(cgpa) + ", below the "
                    + str(probation_cgpa) + " academic standing threshold. "
                    "Talk to your advisor about a recovery plan."
                ),
            },
        )
        if note:
            created.append(note)

    if cgpa >= honors_cgpa:
        note = _create_if_new(
            db, user.id, "honors_eligible",
            dedupe_key=str(honors_cgpa),
            payload={
                "cgpa": cgpa,
                "honors_cgpa": honors_cgpa,
                "total_credit_hours": round(total_credits, 2),
                "message": (
                    "Your CGPA of " + str(cgpa) + " meets the "
                    + str(honors_cgpa) + " honours threshold. Keep it up."
                ),
            },
        )
        if note:
            created.append(note)

    return created


def _check_goal_risk(db: Session, user: User) -> List[Notification]:
    """
    Goal alerts, stated plainly with no false reassurance (rule.md section 8):

      falling_behind_target -> not achievable even in the best case. The
        student needs to revise the target, and is told so.
      target_at_risk        -> still achievable, but the expected case (their
        own historical average) lands below the target.

    Both dedupe on the goal id, so a student gets one alert per goal rather
    than one per recompute. A goal that becomes unachievable after being
    merely at-risk still produces the falling_behind_target alert, because
    that is a different type with its own key.
    """
    created: List[Notification] = []
    for goal in list_goals(db, user.id):
        if goal.achieved_at is not None:
            continue

        scenarios = get_projection_scenarios(db, user.id, goal)
        if not scenarios["has_remaining_courses"]:
            # Nothing left to earn — there is no trajectory to fall behind.
            continue

        expected = scenarios["expected_case"]
        best = scenarios["best_case"]

        if not best["achievable"]:
            note = _create_if_new(
                db, user.id, "falling_behind_target",
                dedupe_key=goal.id,
                payload={
                    "goal_id": goal.id,
                    "target_gpa": scenarios["target_gpa"],
                    "current_gpa": scenarios["current_gpa"],
                    "best_case_projected_gpa": best["projected_gpa"],
                    "remaining_credit_hours": scenarios["remaining_credit_hours"],
                    "message": (
                        "Your " + str(scenarios["target_gpa"]) + " target is no longer reachable "
                        "with " + str(scenarios["remaining_credit_hours"]) + " credit hours left, "
                        "even with top grades throughout. Consider revising the target."
                    ),
                },
            )
            if note:
                created.append(note)
            continue

        if expected["projected_gpa"] < scenarios["target_gpa"]:
            note = _create_if_new(
                db, user.id, "target_at_risk",
                dedupe_key=goal.id,
                payload={
                    "goal_id": goal.id,
                    "target_gpa": scenarios["target_gpa"],
                    "current_gpa": scenarios["current_gpa"],
                    "expected_case_projected_gpa": expected["projected_gpa"],
                    "required_avg_grade_points": expected["required_avg_grade_points"],
                    "remaining_credit_hours": scenarios["remaining_credit_hours"],
                    "message": (
                        "Your expected-case projection is " + str(expected["projected_gpa"]) +
                        ", below your " + str(scenarios["target_gpa"]) + " target. "
                        "It's still reachable, but it needs grades above your current average."
                    ),
                },
            )
            if note:
                created.append(note)

    return created


def refresh_due_notifications(db: Session, user: User) -> List[Notification]:
    """
    Runs every notification check and returns the ones newly created.

    Idempotent: calling it repeatedly creates nothing new until the
    underlying facts change. Safe to call on every feed read and on the mark
    verification path.

    A failure in any single check is logged and swallowed — a notification is
    an assist, and must never take down the request that triggered it (a
    student should still get their grade saved even if an alert can't be
    generated).
    """
    created: List[Notification] = []
    for check in (_check_due_soon, _check_course_reminders, _check_milestones,
                  _check_academic_standing, _check_goal_risk):
        try:
            created.extend(check(db, user))
        except Exception:
            logger.exception("Notification check %s failed for student %s", check.__name__, user.id)
            db.rollback()
    return created


def list_notifications(
    db: Session,
    student_id: str,
    unread_only: bool = False,
    limit: int = 50,
) -> List[Notification]:
    q = db.query(Notification).filter(Notification.student_id == student_id)
    if unread_only:
        q = q.filter(Notification.read_at.is_(None))
    return q.order_by(Notification.created_at.desc()).limit(limit).all()


def mark_read(db: Session, student_id: str, notification_id: str) -> Optional[Notification]:
    """Scoped to its owner — another student's id returns None, not a 200."""
    note = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.student_id == student_id,
    ).first()
    if note is None:
        return None
    if note.read_at is None:
        note.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(note)
    return note


def unread_count(db: Session, student_id: str) -> int:
    return db.query(Notification).filter(
        Notification.student_id == student_id,
        Notification.read_at.is_(None),
    ).count()
