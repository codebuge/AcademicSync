from sqlalchemy import (
    Column, Integer, String, Float, ForeignKey, DateTime, Numeric,
    JSON, Boolean, CheckConstraint, UniqueConstraint, false,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from app.db.session import Base

def generate_uuid():
    return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=True)
    role = Column(String, default="student", nullable=False)  # student, teacher, admin
    current_semester = Column(Integer, default=1, nullable=False)
    # server_default: Supabase's signup trigger inserts rows without this column.
    email_reminders = Column(Boolean, default=False, server_default=false(), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    marks = relationship("Mark", back_populates="student", cascade="all, delete-orphan")
    gpa_history = relationship("GpaHistory", back_populates="student", cascade="all, delete-orphan")
    transcripts = relationship("Transcript", back_populates="student", cascade="all, delete-orphan")
    grading_scales = relationship("GradingScaleRow", back_populates="user", cascade="all, delete-orphan")
    academic_goals = relationship("AcademicGoal", back_populates="student", cascade="all, delete-orphan")
    planned_courses = relationship("PlannedCourse", back_populates="student", cascade="all, delete-orphan")
    saved_plans = relationship("SavedPlan", back_populates="student", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="student", cascade="all, delete-orphan")


class Mark(Base):
    __tablename__ = "marks"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    course_name = Column(String, nullable=False)
    score = Column(Float, nullable=False, default=0.0)
    max_score = Column(Float, nullable=False, default=100.0)
    semester = Column(String, nullable=False)  # e.g., 'Fall 2025', 'Spring 2026'
    credit_hours = Column(Float, nullable=False, default=3.0)
    letter_grade = Column(String, nullable=True)
    status = Column(String, default="draft", nullable=False)  # draft, pending_verification, verified, locked
    source = Column(String, default="manual", nullable=False)  # manual, ocr_extracted, transcript
    # Points at the earlier attempt this mark retakes. Set on the NEW attempt
    # only — the original row is never modified, so flagging a retake can't
    # violate SemesterGuard's lock on a completed semester.
    retake_of_mark_id = Column(
        String, ForeignKey("marks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    student = relationship("User", back_populates="marks")
    # Self-referential: `supersedes` is the attempt this one replaces.
    supersedes = relationship("Mark", remote_side=[id], uselist=False)


class GpaHistory(Base):
    __tablename__ = "gpa_history"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    semester = Column(String, nullable=False)
    gpa = Column(Float, nullable=False)
    cgpa_at_time = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    student = relationship("User", back_populates="gpa_history")


class Transcript(Base):
    __tablename__ = "transcripts"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    semester = Column(String, nullable=True)  # Nullable for overall transcript
    transcript_pdf_url = Column(String, nullable=False)
    screenshot_url = Column(String, nullable=True)
    status = Column(String, default="pending", nullable=False)  # pending, verified, rejected
    parse_status = Column(String, default="pending", nullable=False)  # pending, parsed, failed
    verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    student = relationship("User", back_populates="transcripts")


class GradingScaleRow(Base):
    __tablename__ = "grading_scale_rows"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    min_percent = Column(Float, nullable=True)  # Nullable for non-numeric (I/W/Freeze)
    max_percent = Column(Float, nullable=True)
    letter_grade = Column(String, nullable=False)
    gpa_points = Column(Float, nullable=True)  # Nullable for non-numeric (I/W/Freeze)
    sort_order = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="grading_scales")



# ---------------------------------------------------------------------------
# AI Academic Planning & GPA Prediction module
#
# These tables reference users.id and carry the semester as TEXT, matching
# how Mark already stores it ("Fall 2025"). The design sketch assumed a
# separate `semesters` table with uuid keys; that table does not exist in
# this codebase, so the real column shape is used instead.
#
# Ownership is enforced in the API layer by filtering on
# student_id == current_user.id, the same way `marks` is scoped. The backend
# holds a privileged connection, so Postgres RLS is not the boundary here —
# cross-student isolation is covered by API-level tests.
# ---------------------------------------------------------------------------

class AcademicGoal(Base):
    __tablename__ = "academic_goals"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_gpa = Column(Float, nullable=False)
    target_type = Column(String, nullable=False)  # semester | cumulative
    target_semester = Column(String, nullable=True)  # e.g. 'Spring 2026'
    achieved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("User", back_populates="academic_goals")

    __table_args__ = (
        CheckConstraint("target_gpa > 0", name="ck_goal_target_gpa_positive"),
        CheckConstraint("target_type IN ('semester','cumulative')", name="ck_goal_target_type"),
    )


class PlannedCourse(Base):
    __tablename__ = "planned_courses"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    semester = Column(String, nullable=False)
    course_name = Column(String, nullable=False)
    credit_hours = Column(Float, nullable=False)
    expected_grade_min = Column(String, nullable=True)  # e.g. 'B'
    expected_grade_max = Column(String, nullable=True)  # e.g. 'A'
    status = Column(String, default="planned", nullable=False)  # planned | converted_to_real | dropped
    # Graded work during the semester: [{name, weight, score or None, out_of, due or None}]
    parts = Column(JSON, default=list, server_default="[]", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("User", back_populates="planned_courses")

    __table_args__ = (
        CheckConstraint("credit_hours > 0", name="ck_planned_course_credits_positive"),
        CheckConstraint(
            "status IN ('planned','converted_to_real','dropped')",
            name="ck_planned_course_status",
        ),
    )


class SavedPlan(Base):
    __tablename__ = "saved_plans"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    scenario = Column(JSON, nullable=False)  # { planned_course_id: hypothetical_grade }
    projected_gpa = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("User", back_populates="saved_plans")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    # Explicit dedupe column rather than the design's Postgres expression
    # index on payload->>'semester_id', so the uniqueness guarantee holds on
    # SQLite too and doesn't depend on JSON operator support.
    dedupe_key = Column(String, nullable=False, default="")
    read_at = Column(DateTime(timezone=True), nullable=True)
    emailed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("User", back_populates="notifications")

    __table_args__ = (
        # Rule 8: idempotency enforced by the database, not by application
        # checks alone. Re-running a reminder for the same semester is a
        # no-op instead of a duplicate alert.
        UniqueConstraint("student_id", "type", "dedupe_key", name="uq_notification_dedupe"),
    )
