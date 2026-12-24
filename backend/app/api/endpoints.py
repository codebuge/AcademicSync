from fastapi import APIRouter, Depends, HTTPException, Request, status, File, UploadFile, Form
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List, Optional
import logging
import uuid
import time
from datetime import datetime
import bcrypt
from jose import jwt
from email_validator import validate_email, EmailNotValidError

from app.db.session import get_db
from app.db.models import User, Mark, Transcript, GradingScaleRow, GpaHistory
from app.core.config import settings
from app.services.auth import get_current_user, require_role
from app.services.calculations import (
    calculate_gpa, calculate_cgpa, get_cgpa_projection,
    calculate_gpa_from_courses, get_course_breakdown,
    calculate_public_gpa, calculate_private_gpa, calculate_private_cgpa,
    compute_course_impact, UnknownGradeError, DEFAULT_SCALE,
    is_excluded_grade, score_to_letter, order_semesters, resolve_retakes
)
from app.services.goal_advisor import completed_credit_hours, eligible_marks
from app.services.semester_guard import SemesterGuard, SemesterGuardBlocked
from app.services.pdf_parser import parse_transcript_pdf, map_grade_to_score, courses_match
from app.services.ocr import perform_ocr, parse_grading_scale_table, check_rate_limit
from app.models.schemas import (
    UserResponse, MarkCreate, MarkResponse, TranscriptResponse,
    OcrResponse, OcrGradingScaleResponse, GpaResponse, CgpaResponse,
    ProjectionResponse, ReconciliationResponse, PerformanceAnalysisResponse, SemesterAnalysis,
    MarkUpdate, GpaHistoryResponse, SemesterUpdate, PublicGpaRequest, PublicGpaResponse,
    UserUpdate, SemesterStatusResponse, GradingScaleUpdate, GradingScaleResponse
)
import time

# Initialize Supabase Admin client if configuration is present
supabase_client = None
try:
    if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY:
        from supabase import create_client
        supabase_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
except Exception as e:
    print(f"Supabase client initialization failed: {e}")

logger = logging.getLogger(__name__)
router = APIRouter()


def _immutability_reason(mark) -> Optional[str]:
    """
    Why a mark may not be changed by its owner, or None if it may.

    Marks are created `verified` because this is a self-report tracker — the
    student asserting their own grade (see MarkCreate.status). "Verified" on a
    self-entered mark therefore means "the student says so", not "an
    institution confirmed it", and the student must be able to correct their
    own typo.

    Two things genuinely are not the student's to rewrite:
      - `locked` — SemesterGuard has closed the semester out.
      - transcript-sourced — the value came from an institutional document, so
        editing it would falsify the record.

    Update and delete both route through here; previously update refused every
    `verified` mark while delete allowed it, which (given marks are created
    verified) meant a student could not fix a typo but could delete the mark
    and re-add it.
    """
    if mark.status == "locked":
        return "Cannot modify a locked mark — its semester has been closed out."
    if mark.status == "verified" and mark.source == "transcript":
        return "Cannot modify a mark verified from an official transcript."
    return None


def _validate_retake_target(db, user, mark_id, retake_of_mark_id):
    """
    Checks that a retake reference points at a real earlier attempt the
    student owns.

    Rejects: another student's mark (which would leak its existence and let
    it into this student's GPA), a self-reference, and a two-step cycle.
    Returns the original mark, or raises HTTPException.
    """
    if retake_of_mark_id == mark_id:
        raise HTTPException(status_code=422, detail="A mark cannot be a retake of itself.")

    original = db.query(Mark).filter(
        Mark.id == retake_of_mark_id,
        Mark.student_id == user.id,
    ).first()
    if original is None:
        raise HTTPException(status_code=404, detail="Original attempt not found.")

    if mark_id is not None and original.retake_of_mark_id == mark_id:
        raise HTTPException(
            status_code=422,
            detail="That would make two marks retakes of each other.",
        )
    return original


def _on_marks_changed(db, user):
    """
    The event path for a mark write — this codebase's equivalent of the
    recalculate_gpa() trigger described in architecture.md section 3.

    Drops the student's cached projections so the dashboard can't serve a
    stale GPA, then runs the notification checks so a "target at risk" alert
    lands in the same request cycle as the grade that caused it.

    Deliberately non-fatal: a failure here must never lose the student's
    grade, which is already committed by the time this runs.
    """
    from app.services import cache
    from app.services.notification_engine import refresh_due_notifications

    try:
        cache.invalidate_student(user.id)
    except Exception as exc:
        print(f"Cache invalidation failed for {user.id}: {exc}")

    try:
        refresh_due_notifications(db, user)
    except Exception as exc:
        print(f"Notification refresh failed for {user.id}: {exc}")


# In-memory rate limiting fallback for public calculator
public_rates = {}

def check_public_rate_limit(client_ip: str) -> Optional[int]:
    """
    Checks if a client IP is within the rate limit (max 30 calls/IP/hour).
    Returns None if allowed, or retry_after (int seconds) if rate limited.
    """
    key = f"public_gpa_rate:{client_ip}"
    now = int(time.time())
    one_hour_ago = now - 3600

    from app.services.ocr import redis_client
    if redis_client:
        try:
            # Clean up old timestamps
            redis_client.zremrangebyscore(key, 0, one_hour_ago)
            # Count remaining timestamps
            count = redis_client.zcard(key)
            if count >= 30:
                # Find oldest timestamp to compute Retry-After
                oldest_elements = redis_client.zrange(key, 0, 0, withscores=True)
                if oldest_elements:
                    oldest_time = int(oldest_elements[0][1])
                    retry_after = 3600 - (now - oldest_time)
                    return max(1, retry_after)
                return 3600
            # Add current timestamp
            redis_client.zadd(key, {str(now): now})
            redis_client.expire(key, 3600)
            return None
        except Exception as e:
            print(f"Redis public rate limit check failed: {e}. Falling back to memory.")

    # Memory fallback
    timestamps = public_rates.get(client_ip, [])
    timestamps = [t for t in timestamps if t > one_hour_ago]
    if len(timestamps) >= 30:
        public_rates[client_ip] = timestamps
        retry_after = 3600 - (now - timestamps[0])
        return max(1, retry_after)
    timestamps.append(now)
    public_rates[client_ip] = timestamps
    return None

@router.post("/public/gpa-calculator", response_model=PublicGpaResponse)
def public_gpa_calculator(payload: PublicGpaRequest, request: Request):
    """
    Public unauthenticated GPA calculator endpoint.
    """
    # 1. Rate Limit check
    client_ip = request.client.host if request.client else "unknown"
    retry_after = check_public_rate_limit(client_ip)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Max 30 public GPA calculations per hour.",
            headers={"Retry-After": str(retry_after)}
        )

    # 2. Validation: Max 20 courses per request
    if not payload.courses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Courses list cannot be empty."
        )
    if len(payload.courses) > 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cannot calculate more than 20 courses at once."
        )

    # 3. Calculate via Public Pathway
    try:
        return calculate_public_gpa(payload.courses, payload.grading_scale)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Calculation failed: {str(e)}"
        )


# --- AUTH ENDPOINTS ---

# Only used when Supabase is not configured (local tests). bcrypt hashes, never passwords.
LOCAL_PASSWORD_HASHES = {}
TRANSCRIPT_DIFFS = {}

@router.post("/auth/signup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    email: str = Form(...),
    password: str = Form(...),
    full_name: Optional[str] = Form(None),
    current_semester: int = Form(1),
    grading_scale_image: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Register a new user. Performs grading scale table OCR parsing on the uploaded screenshot first.
    If OCR fails, rolls back and returns 422 with the specific error code.
    If successful, registers the user in Supabase and saves their custom grading scale.
    """
    # Validate email
    try:
        # check_deliverability=False keeps this to syntax validation. The
        # default performs a live DNS/MX lookup, which puts a network call in
        # the signup path — it fails outright offline and adds latency and
        # flakiness when DNS is slow.
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid email format"
        )

    # Validate password length
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must be at least 8 characters long"
        )

    # 1. Read and validate the image file
    try:
        image_bytes = await grading_scale_image.read()
    except Exception as e:
        raise HTTPException(status_code=422, detail="Failed to read grading scale image.")

    # 2. Run OCR grading scale table parsing
    ocr_res = parse_grading_scale_table(image_bytes)
    if ocr_res.get("error_code") is not None:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": "Failed to parse grading scale screenshot.",
                "code": ocr_res["error_code"]
            }
        )

    scale_rows = ocr_res["rows"]

    # 3. Check duplicate email in local database
    existing_user = db.query(User).filter(User.email == email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered. User already exists."
        )

    user_id = None
    # 4. Create user in Supabase Auth using Admin API
    if supabase_client:
        try:
            auth_res = supabase_client.auth.admin.create_user({
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {
                    "full_name": full_name,
                    "role": "student",
                    "current_semester": current_semester
                }
            })
            if auth_res.user:
                user_id = auth_res.user.id
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Supabase auth registration failed: {str(e)}"
            )
    else:
        # Fallback for local tests when Supabase is not configured
        user_id = str(uuid.uuid4())

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration failed. Could not retrieve user ID."
        )

    # 5. Insert or update user profile and grading scale rows into database in a transaction
    try:
        user = db.query(User).filter((User.id == user_id) | (User.email == email)).first()
        if user:
            user.full_name = full_name
            user.role = "student"
            user.current_semester = current_semester
        else:
            user = User(
                id=user_id,
                email=email,
                full_name=full_name,
                role="student",
                current_semester=current_semester
            )
            db.add(user)
        
        # Add grading scale rows
        for row in scale_rows:
            db_row = GradingScaleRow(
                user_id=user_id,
                min_percent=row["min_percent"],
                max_percent=row["max_percent"],
                letter_grade=row["letter_grade"],
                gpa_points=row["gpa_points"],
                sort_order=row["sort_order"]
            )
            db.add(db_row)
            
        db.commit()
        db.refresh(user)
        if not supabase_client:
            LOCAL_PASSWORD_HASHES[email] = bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt())
        return user
    except Exception as e:
        db.rollback()
        # If db creation fails, attempt to delete Supabase user to keep in sync
        if supabase_client and user_id:
            try:
                supabase_client.auth.admin.delete_user(user_id)
            except:
                pass
        logger.error("Saving a new account failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save your account. Please try again."
        )


@router.post("/auth/login")
def login(
    username: str = Form(...),  # OAuth2 password flow uses username parameter for email
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    """
    Wrapper endpoint for logging in.
    Returns access_token and token_type.
    """
    if supabase_client:
        try:
            res = supabase_client.auth.sign_in_with_password({
                "email": username,
                "password": password
            })
            if res and res.session:
                return {
                    "access_token": res.session.access_token,
                    "token_type": "bearer",
                    "user": res.user
                }
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Login succeeded but no session was returned — check email confirmation status"
                )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Login failed: {str(e)}"
            )
    else:
        # Local fallback for tests when Supabase is not configured
        user = db.query(User).filter(User.email == username).first()
        stored = LOCAL_PASSWORD_HASHES.get(username)
        if not user or not stored or not bcrypt.checkpw(password.encode()[:72], stored):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials"
            )
        
        # Generate mock JWT for tests
        jwt_secret = settings.SUPABASE_JWT_SECRET or settings.SECRET_KEY
        if not jwt_secret:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="JWT secret configuration is missing."
            )
        try:
            payload = {"sub": user.id, "email": user.email, "role": user.role}
            token = jwt.encode(payload, jwt_secret, algorithm="HS256")
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to sign JWT token: {str(e)}"
            )

        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role
            }
        }


# --- USER PROFILE ENDPOINTS ---

@router.get("/users/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """
    Get current user profile.
    """
    return current_user


@router.patch("/users/me", response_model=UserResponse)
def update_me(
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update current user profile.
    """
    if payload.email_reminders is not None:
        if payload.email_reminders and not settings.SMTP_HOST:
            raise HTTPException(status_code=503, detail="Email reminders are not set up on this server yet.")
        current_user.email_reminders = payload.email_reminders
    if payload.full_name is not None:
        current_user.full_name = payload.full_name
        # If Supabase client is active, update Supabase user metadata as well
        if supabase_client:
            try:
                supabase_client.auth.admin.update_user_by_id(
                    current_user.id,
                    {"user_metadata": {"full_name": payload.full_name}}
                )
            except Exception as e:
                print(f"Failed to update Supabase metadata: {e}")
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/users/me/semester", response_model=SemesterStatusResponse)
def get_semester_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Whether the current semester is complete, and if not, what is missing.
    """
    return SemesterGuard.advance_status(db, current_user)


@router.patch("/users/me/semester", response_model=UserResponse)
def increment_semester(
    payload: Optional[SemesterUpdate] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Move to the next semester once the current one is complete, or, to correct
    a wrong number, set current_semester directly in the body.
    """
    if current_user.role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only students can update their semester."
        )
    
    if payload and payload.current_semester is not None:
        if payload.current_semester < 1 or payload.current_semester > 12:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Semester must be between 1 and 12."
            )
        current_user.current_semester = payload.current_semester
    else:
        semester_status = SemesterGuard.advance_status(db, current_user)
        if not semester_status["ready"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=semester_status["reason"])
        current_user.current_semester += 1
        
    db.commit()
    db.refresh(current_user)
    return current_user


# --- GRADING SCALE ENDPOINTS ---

def _scale_response(scale_rows) -> dict:
    """Scored rows, best grade first. I/W/Freeze rows are not editable: they never count."""
    rows = [
        {"letter_grade": r.letter_grade, "min_percent": r.min_percent, "gpa_points": r.gpa_points}
        for r in scale_rows if r.min_percent is not None and r.gpa_points is not None
    ]
    is_default = not rows
    if is_default:
        rows = [
            {"letter_grade": letter, "min_percent": low, "gpa_points": points}
            for letter, low, points in DEFAULT_SCALE
        ]
    rows.sort(key=lambda r: r["min_percent"], reverse=True)
    return {"rows": rows, "is_default": is_default}


@router.get("/grading-scale", response_model=GradingScaleResponse)
def get_grading_scale(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    The student's grading scale, or the default one if they have none.
    """
    return _scale_response(
        db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
    )


@router.put("/grading-scale", response_model=GradingScaleResponse)
def replace_grading_scale(
    payload: GradingScaleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Replace the student's scale and bring their existing marks in line with it.
    """
    rows = sorted(payload.rows, key=lambda r: r.min_percent, reverse=True)
    letters = [r.letter_grade.upper() for r in rows]
    if len(set(letters)) != len(rows):
        raise HTTPException(status_code=422, detail="Each letter grade can appear only once.")
    if len({r.min_percent for r in rows}) != len(rows):
        raise HTTPException(status_code=422, detail="Two grades cannot start at the same percent.")
    if rows[-1].min_percent != 0:
        raise HTTPException(status_code=422, detail="The lowest grade must start at 0%, so every score gets a grade.")
    excluded = [letter for letter in letters if is_excluded_grade(letter)]
    if excluded:
        raise HTTPException(status_code=422, detail=f"{excluded[0]} never counts toward GPA, so it cannot have points.")

    # Two saves at once would otherwise both insert a full set of rows.
    db.query(User).filter(User.id == current_user.id).with_for_update().one()
    db.query(GradingScaleRow).filter(
        GradingScaleRow.user_id == current_user.id,
        GradingScaleRow.min_percent.isnot(None),
    ).delete(synchronize_session=False)

    new_rows = []
    upper = 100.0
    for i, (row, letter) in enumerate(zip(rows, letters)):
        new_rows.append(GradingScaleRow(
            user_id=current_user.id, letter_grade=letter, gpa_points=row.gpa_points,
            min_percent=row.min_percent, max_percent=upper, sort_order=i,
        ))
        upper = row.min_percent
    db.add_all(new_rows)

    for mark in db.query(Mark).filter(Mark.student_id == current_user.id).all():
        if is_excluded_grade(mark.letter_grade):
            continue
        if mark.source == "transcript" and mark.letter_grade:
            # The letter is the official part; its score was derived from the old scale.
            try:
                mark.score = map_grade_to_score(mark.letter_grade, new_rows)
            except UnknownGradeError:
                continue
        else:
            mark.letter_grade = score_to_letter(mark.score, new_rows)

    db.commit()
    _on_marks_changed(db, current_user)
    return _scale_response(new_rows)


# --- MARKS ENDPOINTS ---

@router.post("/marks", response_model=MarkResponse, status_code=status.HTTP_201_CREATED)
def create_mark(
    mark_in: MarkCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Create a new course mark. Always creates for the authenticated student (JWT identity).
    """
    # Always use JWT identity — never trust request body for student_id
    student_id = current_user.id

    # Fetch student's own grading scale to compute letter grade
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == student_id).all()

    letter_grade = score_to_letter(mark_in.score, scale_rows)

    retake_of = getattr(mark_in, "retake_of_mark_id", None)
    if retake_of:
        _validate_retake_target(db, current_user, None, retake_of)

    mark = Mark(
        student_id=student_id,
        course_name=mark_in.course_name,
        score=mark_in.score,
        max_score=mark_in.max_score,
        semester=mark_in.semester,
        credit_hours=mark_in.credit_hours,
        letter_grade=letter_grade,
        status=getattr(mark_in, "status", None) or "verified",
        source="manual",
        retake_of_mark_id=retake_of,
    )
    db.add(mark)
    db.commit()
    db.refresh(mark)
    _on_marks_changed(db, current_user)
    return mark


@router.get("/marks", response_model=List[MarkResponse])
def get_marks(
    semester: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieve marks for the authenticated student.
    """
    marks = db.query(Mark).filter(Mark.student_id == current_user.id).all()
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()

    counted = {m.id for m in resolve_retakes(marks, scale_rows, settings.RETAKE_POLICY)}
    for m in marks:
        m.replaced = m.id not in counted

    return [m for m in marks if not semester or m.semester == semester]


@router.patch("/marks/{mark_id}", response_model=MarkResponse)
def update_mark(
    mark_id: str,
    mark_in: MarkUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update a mark.

    The owner may correct their own self-reported marks. Locked marks and
    transcript-verified marks are immutable (see _immutability_reason).
    Status cannot be set to 'verified' or 'locked' directly by the student —
    those transitions belong to SemesterGuard and transcript reconciliation.
    """
    mark = db.query(Mark).filter(Mark.id == mark_id).first()
    if not mark:
        raise HTTPException(status_code=404, detail="Mark not found.")
    if mark.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to edit this mark.")

    requested = mark_in.model_dump(exclude_unset=True)
    # Flagging a course as a retake is relationship metadata, not a grade
    # edit: it changes no score or status, and it never touches the original
    # attempt. So it is allowed on a verified/locked mark, while any other
    # field on such a mark stays locked (backlog Tier 1 #4).
    retake_only = set(requested.keys()) == {"retake_of_mark_id"}

    blocked = _immutability_reason(mark)
    if blocked and not retake_only:
        raise HTTPException(status_code=403, detail=blocked)
    # Block direct status promotion to verified or locked
    if mark_in.status in ("verified", "locked"):
        raise HTTPException(status_code=403, detail="Cannot set mark status to verified or locked directly.")

    # Apply updates
    update_data = requested
    if update_data.get("retake_of_mark_id"):
        _validate_retake_target(db, current_user, mark.id, update_data["retake_of_mark_id"])

    for field, value in update_data.items():
        setattr(mark, field, value)

    # Recompute letter grade if score changed
    if "score" in update_data:
        scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
        mark.letter_grade = score_to_letter(mark.score, scale_rows)

    db.commit()
    db.refresh(mark)
    _on_marks_changed(db, current_user)
    return mark


@router.delete("/marks/{mark_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mark(
    mark_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Delete a mark.

    Same boundary as update: the owner may remove their own self-reported
    marks, but not a locked one or one verified from an official transcript.
    """
    mark = db.query(Mark).filter(Mark.id == mark_id).first()
    if not mark:
        raise HTTPException(status_code=404, detail="Mark not found.")
    if mark.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this mark.")
    blocked = _immutability_reason(mark)
    if blocked:
        raise HTTPException(status_code=403, detail=blocked)

    db.delete(mark)
    db.commit()
    _on_marks_changed(db, current_user)
    return None


# --- OCR ENDPOINTS ---

@router.post("/ocr/extract", response_model=OcrResponse)
def ocr_extract(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    """
    Upload an image of a marksheet, run OCR, and return parsed courses with confidence ratings.
    Gated by Redis rate limits.
    """
    # Rate Limit check
    if not check_rate_limit(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Max 10 OCR calls per hour."
        )

    # Validate size first (before reading into memory)
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    if file_size > 5242880:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds the 5MB limit."
        )

    # Validate image MIME
    valid_mimes = ["image/png", "image/jpeg", "image/webp", "image/jpg"]
    if file.content_type not in valid_mimes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid image MIME type."
        )

    try:
        image_bytes = file.file.read()
        res = perform_ocr(image_bytes)
        return res
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(ve)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"OCR processing failed: {str(e)}"
        )


# --- TRANSCRIPT ENDPOINTS ---

@router.post("/transcripts", response_model=ReconciliationResponse)
def upload_and_parse_transcript(
    file: UploadFile = File(...),
    semester: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Upload PDF transcript, run OCR, and reconcile against student's pending marks.
    Gated to Semester 2+ using SemesterGuard.

    `semester` is a FORM field, not a query parameter. This request is
    multipart (it carries the PDF), and every client sends the semester as a
    form field alongside it. Declared as a bare Optional it was read as a
    query param, so it arrived as None on every real request — which silently
    disabled the duplicate-transcript check below and let a re-upload insert a
    second copy of every course, inflating the student's credit hours and GPA.
    """
    # Semester Guard check
    SemesterGuard.check_transcript_upload(current_user.current_semester)

    # Validate size first (before reading into memory)
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    if file_size > 10485760:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds the 10MB limit."
        )

    # Validate PDF MIME
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File must be a PDF."
        )

    # Duplicate check for the same semester
    if semester:
        existing = db.query(Transcript).filter(
            Transcript.student_id == current_user.id,
            Transcript.semester == semester
        ).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Transcript for this semester already uploaded."
            )

    # Create pending transcript record
    transcript = Transcript(
        student_id=current_user.id,
        semester=semester,
        transcript_pdf_url=f"transcripts/{current_user.id}/{file.filename}",
        status="pending",
        parse_status="pending"
    )
    db.add(transcript)
    db.commit()
    db.refresh(transcript)

    try:
        file_bytes = file.file.read()

        parsed_semesters = parse_transcript_pdf(file_bytes)
        if not parsed_semesters:
            transcript.parse_status = "failed"
            db.commit()
            return {
                "verified_count": 0,
                "new_count": 0,
                "unmatched": []
            }

        # Reconciliation logic
        scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
        
        verified_count = 0
        new_count = 0
        unmatched_courses = []
        unparsed_courses = []

        # Find target semester from file or body
        target_sem = semester or (parsed_semesters[0]["semester_name"] if parsed_semesters else None)
        if not target_sem:
            raise ValueError("Target semester name not detected.")

        # Get existing pending marks in database for target semester
        db_marks = db.query(Mark).filter(
            Mark.student_id == current_user.id,
            Mark.semester == target_sem
        ).all()
        # ponytail: linear scan per transcript course instead of a dict
        # lookup — matching is fuzzier than equality (see courses_match), and
        # both lists are one student's courses for one semester. Index by
        # course code if a student ever has hundreds.
        matched_ids = set()

        for parsed_sem_block in parsed_semesters:
            # Reconcile only matching semesters if target semester specified
            if semester and parsed_sem_block["semester_name"].lower() != semester.lower():
                continue
                
            for course in parsed_sem_block["courses"]:
                try:
                    score = map_grade_to_score(course["grade"], scale_rows)
                except UnknownGradeError:
                    # Unrecognised grade — record it as unparseable rather
                    # than inventing a score the student never earned.
                    unparsed_courses.append(course["course_name"])
                    continue

                # An excluded code (I/P/NP/W) has no numeric score. The mark
                # is still recorded so the student sees the course, but
                # letter_grade keeps it out of every GPA calculation.
                score = 0.0 if score is None else score

                existing = next(
                    (m for m in db_marks
                     if m.id not in matched_ids
                     and courses_match(m.course_name, course["course_name"])),
                    None,
                )
                if existing is not None:
                    # Match! Promote to verified
                    mark = existing
                    mark.status = "verified"
                    mark.source = "transcript"
                    mark.score = score
                    mark.letter_grade = course["grade"]
                    verified_count += 1
                    matched_ids.add(mark.id)
                else:
                    # New mark! Insert directly as verified
                    new_mark = Mark(
                        student_id=current_user.id,
                        course_name=course["course_name"],
                        score=score,
                        semester=parsed_sem_block["semester_name"],
                        credit_hours=course["credit_hours"],
                        letter_grade=course["grade"],
                        status="verified",
                        source="transcript"
                    )
                    db.add(new_mark)
                    new_count += 1

        # Unmatched marks: pending marks in db that weren't found in transcript
        for mark in db_marks:
            if mark.id not in matched_ids and mark.status == "pending_verification":
                unmatched_courses.append(mark.course_name)

        # Courses whose grade code we couldn't map also need the student's
        # attention, so they surface in the same list rather than vanishing.
        unmatched_courses.extend(unparsed_courses)

        # Update transcript status
        transcript.parse_status = "parsed"
        transcript.status = "verified"
        transcript.verified_at = datetime.utcnow()
        db.commit()

        # Store diff in memory for get_transcript_diff
        diff_data = {
            "verified_count": verified_count,
            "new_count": new_count,
            "unmatched": unmatched_courses
        }
        TRANSCRIPT_DIFFS[transcript.id] = diff_data

        # Transcript reconciliation promotes marks to verified, so the same
        # invalidate-and-notify path a manual mark write takes must run here.
        _on_marks_changed(db, current_user)
        return diff_data

    except Exception as e:
        db.rollback()
        transcript.parse_status = "failed"
        db.commit()
        logger.error("Transcript processing failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not read this transcript. Please check the file and try again."
        )


@router.get("/transcripts/{transcript_id}", response_model=TranscriptResponse)
def get_transcript(
    transcript_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get a single transcript by ID. Student can only access their own.
    """
    transcript = db.query(Transcript).filter(Transcript.id == transcript_id).first()
    if not transcript:
        raise HTTPException(status_code=404, detail="Transcript not found.")
    if transcript.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this transcript.")
    return transcript


@router.get("/transcripts/{transcript_id}/diff", response_model=ReconciliationResponse)
def get_transcript_diff(
    transcript_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get the reconciliation diff for a parsed transcript.
    """
    transcript = db.query(Transcript).filter(Transcript.id == transcript_id).first()
    if not transcript:
        raise HTTPException(status_code=404, detail="Transcript not found.")
    if transcript.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this transcript.")
    
    diff = TRANSCRIPT_DIFFS.get(transcript_id)
    if not diff:
        diff = {
            "verified_count": 0,
            "new_count": 0,
            "unmatched": []
        }
    return diff


@router.get("/transcripts", response_model=List[TranscriptResponse])
def get_transcripts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    List transcript upload history with status tags. Student sees only their own.
    """
    return db.query(Transcript).filter(Transcript.student_id == current_user.id).all()


# --- GPA HISTORY ENDPOINT ---

@router.get("/gpa_history", response_model=List[GpaHistoryResponse])
def get_gpa_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Return all GPA history entries for the current student (for trend chart).
    """
    results = (
        db.query(GpaHistory)
        .filter(GpaHistory.student_id == current_user.id)
        .all()
    )
    if results:
        order = order_semesters(results)
        results.sort(key=lambda r: order.index(r.semester))
        return results

    # Fallback: dynamically calculate trend (especially on SQLite where Postgres triggers don't run)
    all_marks = db.query(Mark).filter(Mark.student_id == current_user.id).all()
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
    
    verified_marks = [m for m in all_marks if m.status.lower() == "verified"]
    if not verified_marks:
        return []
        
    semesters = order_semesters(verified_marks)
    
    history = []
    accumulated_marks = []
    for sem in semesters:
        sem_marks = [m for m in verified_marks if m.semester == sem]
        gpa = calculate_gpa(sem_marks, scale_rows)
        accumulated_marks.extend(sem_marks)
        cgpa_at_time = calculate_cgpa(accumulated_marks, scale_rows)
        history.append({
            "student_id": current_user.id,
            "semester": sem,
            "gpa": gpa,
            "cgpa_at_time": cgpa_at_time,
        })
    return history


# --- GPA & CGPA ENDPOINTS ---

@router.get("/gpa", response_model=GpaResponse)
def get_semester_gpa(
    semester: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Calculate weighted semester GPA using verified marks and custom user scale.
    """
    marks = db.query(Mark).filter(
        Mark.student_id == current_user.id,
        Mark.semester == semester
    ).all()
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
    
    gpa = calculate_private_gpa(marks, scale_rows)
    verified_marks = [m for m in marks if m.status.lower() == "verified"]
    total_credits = sum(m.credit_hours for m in verified_marks)
    
    return {
        "semester": semester,
        "gpa": gpa,
        "total_credits": total_credits
    }


@router.get("/cgpa", response_model=CgpaResponse)
def get_user_cgpa(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Calculate cumulative verified CGPA across all semesters.
    """
    all_marks = db.query(Mark).filter(Mark.student_id == current_user.id).all()
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
    
    cgpa = calculate_private_cgpa(all_marks, scale_rows)
    verified_marks = [m for m in all_marks if m.status.lower() == "verified"]
    total_verified_credits = completed_credit_hours(eligible_marks(db, current_user.id), scale_rows)
    
    unique_semesters = len({m.semester for m in verified_marks})
    
    return {
        "cgpa": cgpa,
        "total_verified_credits": total_verified_credits,
        "verified_semesters_count": unique_semesters
    }


@router.get("/analysis", response_model=PerformanceAnalysisResponse)
def get_analysis(
    target: Optional[float] = None,
    remaining: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieve performance trend and projection data.
    """
    all_marks = db.query(Mark).filter(Mark.student_id == current_user.id).all()
    scale_rows = db.query(GradingScaleRow).filter(GradingScaleRow.user_id == current_user.id).all()
    
    cgpa = calculate_cgpa(all_marks, scale_rows)
    
    # Calculate semester-by-semester analysis
    semesters = order_semesters(all_marks)
    semesters_performance = []
    
    for sem in semesters:
        sem_marks = [m for m in all_marks if m.semester == sem]
        gpa = calculate_gpa(sem_marks, scale_rows)
        
        verified_marks = [m for m in sem_marks if m.status.lower() == "verified"]
        total_credits = sum(m.credit_hours for m in sem_marks)
        
        semesters_performance.append(
            SemesterAnalysis(
                semester_name=sem,
                gpa=gpa,
                verified_only_gpa=gpa,
                status="verified" if any(m.status.lower() == "verified" for m in sem_marks) else "draft",
                credits=total_credits
            )
        )
        
    verification_summary = {
        "draft": 0,
        "pending_verification": 0,
        "verified": 0,
        "locked": 0
    }
    for m in all_marks:
        status_key = m.status.lower()
        if status_key in verification_summary:
            verification_summary[status_key] += 1
            
    # Calculate projection if parameters supplied
    projection = None
    if target is not None and remaining is not None:
        completed_credits = completed_credit_hours(eligible_marks(db, current_user.id), scale_rows)
        proj_res = get_cgpa_projection(
            target_cgpa=target,
            remaining_semesters=remaining,
            current_cgpa=cgpa,
            completed_credits=completed_credits,
            scale_rows=scale_rows
        )
        projection = ProjectionResponse(
            target_cgpa=target,
            remaining_semesters=remaining,
            required_gpa=proj_res["required_gpa"],
            achievable=proj_res["achievable"]
        )
        
    return {
        "cgpa": cgpa,
        "semesters_performance": semesters_performance,
        "total_courses_count": len(all_marks),
        "verification_summary": verification_summary,
        "projection": projection
    }
