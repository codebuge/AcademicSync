from sqlalchemy.orm import Session
from app.db.models import Mark, PlannedCourse, User
from app.services.calculations import GPA_ELIGIBLE_STATUSES, order_semesters, semester_key
from app.services.pdf_parser import courses_match

LAST_SEMESTER = 12


class SemesterGuardBlocked(Exception):
    def __init__(self, detail: str, code: str = "SEMESTER_GUARD_BLOCKED"):
        self.detail = detail
        self.code = code
        # Without this, str(exc) is "" and the reason is lost in logs and
        # in any handler that stringifies the exception instead of reading
        # .detail.
        super().__init__(detail)


class SemesterGuard:
    # State list
    DRAFT = "draft"
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    LOCKED = "locked"

    # Define valid transitions: { current_state: [allowed_next_states] }
    TRANSITIONS = {
        DRAFT: [PENDING_VERIFICATION],
        PENDING_VERIFICATION: [VERIFIED, DRAFT],
        VERIFIED: [LOCKED, DRAFT],
        LOCKED: []  # Terminal state
    }

    @classmethod
    def can_modify_marks(cls, semester_status: str) -> bool:
        """
        Marks can only be created, updated, or deleted if the semester is in DRAFT state.
        """
        return semester_status.lower() == cls.DRAFT

    @classmethod
    def validate_transition(cls, current_status: str, target_status: str) -> bool:
        """
        Validates whether transitioning from current_status to target_status is allowed.
        """
        cur = current_status.lower()
        tgt = target_status.lower()
        if cur not in cls.TRANSITIONS:
            return False
        return tgt in cls.TRANSITIONS[cur]

    @classmethod
    def check_transcript_upload(cls, current_semester: int):
        """
        Block transcript uploads if semester is 1.
        """
        if current_semester < 2:
            raise SemesterGuardBlocked(
                detail="Transcript upload available from Semester 2 onwards",
                code="SEMESTER_GUARD_BLOCKED"
            )

    @classmethod
    def advance_status(cls, db: Session, user: User) -> dict:
        """
        Whether the student has finished their current semester: at least one
        graded course in it, none still waiting for a grade.
        """
        number = user.current_semester
        marks = db.query(Mark).filter(Mark.student_id == user.id).all()
        planned = db.query(PlannedCourse).filter(
            PlannedCourse.student_id == user.id, PlannedCourse.status == "planned",
        ).all()

        labels = order_semesters(marks + planned)
        current = [s for s in labels if semester_key(s) == ("numbered", (number, 0))]
        if not current and len(labels) >= number:
            # Students who write "Fall 2025": their Nth semester is the current one.
            nth = labels[number - 1]
            if (semester_key(nth) or ("other",))[0] != "numbered":
                current = [nth]
        label = current[0] if current else f"Semester {number}"

        taken = [m for m in marks if m.semester in current]
        graded = [m for m in taken if (m.status or "").lower() in GPA_ELIGIBLE_STATUSES]
        missing = [
            c.course_name for c in planned
            if c.semester in current and not any(courses_match(c.course_name, m.course_name) for m in taken)
        ]
        unconfirmed = [m.course_name for m in taken if m not in graded]

        reason = None
        if number >= LAST_SEMESTER:
            reason = f"Semester {LAST_SEMESTER} is the last one you can track."
        elif missing:
            reason = "Enter a grade for " + ", ".join(missing) + "."
        elif unconfirmed:
            reason = "These marks are not confirmed yet: " + ", ".join(unconfirmed) + "."
        elif not graded:
            reason = f"Add your {label} courses and marks first."
        return {
            "current_semester": number, "label": label, "graded_count": len(graded),
            "missing": missing, "ready": reason is None, "reason": reason,
        }

    @classmethod
    def promote_marks_on_verification(cls, db: Session, student_id: str, semester: str):
        """
        On transcript verified: promote matching pending_verification marks -> verified for that semester.
        """
        marks = db.query(Mark).filter(
            Mark.student_id == student_id,
            Mark.semester == semester,
            Mark.status == "pending_verification"
        ).all()
        for mark in marks:
            mark.status = "verified"
        db.commit()
