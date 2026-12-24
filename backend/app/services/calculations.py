import re
from typing import List, Optional, Any, TypedDict

# GPA-eligible mark statuses. `verified` marks are still inside an open
# semester; `locked` marks belong to a semester that SemesterGuard has
# closed out. Both must count toward GPA/CGPA — only `draft` and
# `pending_verification` marks are excluded.
GPA_ELIGIBLE_STATUSES = ("verified", "locked")

DEFAULT_CREDITS_PER_SEMESTER = 15.0

# Grade codes that are recorded on a transcript but are intentionally
# excluded from GPA: Incomplete, Pass, No-Pass, Withdrawn, Frozen.
# A course carrying one of these has no grade points — it must never be
# substituted with a fabricated score (the old pdf_parser bug) nor treated
# as an F.
EXCLUDED_GRADE_CODES = frozenset({"I", "P", "NP", "W", "FRZ", "FREEZE"})

# Canonical letter -> grade points map. This is the SINGLE source of truth
# for letter-grade scoring; pdf_parser imports it rather than keeping its
# own copy, so the two can no longer drift apart.
GRADE_TO_POINTS = {
    "A+": 4.0, "A": 4.0, "A-": 3.7,
    "B+": 3.3, "B": 3.0, "B-": 2.7,
    "C+": 2.3, "C": 2.0, "C-": 1.7,
    "D+": 1.3, "D": 1.0, "D-": 0.7,
    "F": 0.0,
}

# Scale used until a student saves their own: (letter, minimum percent, points),
# best grade first. Covers 0-100 fully.
DEFAULT_SCALE = (
    ("A", 91, 4.0), ("A-", 80, 3.66),
    ("B+", 75, 3.3), ("B", 71, 3.0), ("B-", 68, 2.66),
    ("C+", 64, 2.33), ("C", 61, 2.0), ("C-", 58, 1.66),
    ("D+", 54, 1.33), ("D", 50, 1.0),
    ("F", 0, 0.0),
)


_SEASONS = (("winter", 1), ("spring", 2), ("summer", 3), ("fall", 4), ("autumn", 4))


def semester_key(label: str):
    """("dated", ...) for "Fall 2025", ("numbered", ...) for "Semester 3", else None."""
    text = (label or "").lower()
    year = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text)
    season = next((rank for name, rank in _SEASONS if name in text), 0)
    if year:
        rest = text[:year.start()] + " " + text[year.end():]
        return "dated", (int(year.group()), season, *map(int, re.findall(r"\d+", rest)))
    numbers = tuple(map(int, re.findall(r"\d+", text)))
    return ("numbered", (*numbers, season)) if numbers else None


def order_semesters(rows: List[Any]) -> List[str]:
    """
    Distinct semester labels of marks (or any rows with a semester), oldest first.

    Labels are free text. When they are not all of one readable kind, nothing
    says how "Semester 2" and "Fall 2025" relate, so the order falls back to
    when each semester was first entered.
    """
    first_added = {}
    for r in rows:
        created = getattr(r, "created_at", None)
        seen = first_added.get(r.semester)
        if r.semester not in first_added or (created is not None and (seen is None or created < seen)):
            first_added[r.semester] = created

    keys = {label: semester_key(label) for label in first_added}
    if len({key and key[0] for key in keys.values()}) == 1 and None not in keys.values():
        return sorted(keys, key=lambda label: (keys[label], label))
    return sorted(first_added, key=lambda label: (first_added[label] is None, first_added[label] or 0, label))


class ScoreOutOfRangeError(ValueError):
    """
    Raised when a score does not match any row in the grading scale.

    This is a genuine data problem (bad score, or a misconfigured/incomplete
    scale) and must never be conflated with a score that matched a row which
    is intentionally excluded from GPA (e.g. Incomplete/Withdrawn/Freeze
    bands with gpa_points = None). Callers should catch this explicitly
    rather than treating it the same as an excluded grade.
    """

    def __init__(self, score: float):
        self.score = score
        super().__init__(f"Score {score} does not match any row in the grading scale")


class UnknownGradeError(ValueError):
    """
    Raised when a letter grade maps to neither a scale row, the canonical
    GRADE_TO_POINTS map, nor the excluded-code set.

    Mirrors ScoreOutOfRangeError: a genuinely unrecognised grade is a data
    problem and must be surfaced, never silently converted into a made-up
    score (the pre-existing `return 70.0` fallback) or a 0.0 that reads to
    the student as an F they never received.
    """

    def __init__(self, grade: str):
        self.grade = grade
        super().__init__(f"Grade '{grade}' is not recognised by this grading scale")


def is_excluded_grade(letter_grade: Optional[str]) -> bool:
    """
    True if a letter grade is one of the codes excluded from GPA
    (I/P/NP/W/FRZ). None/empty is NOT excluded — a mark with no letter grade
    is scored from its numeric score as usual.
    """
    if not letter_grade:
        return False
    return letter_grade.strip().upper() in EXCLUDED_GRADE_CODES


def letter_to_grade_points(
    letter_grade: str,
    scale_rows: List[Any] = None,
) -> Optional[float]:
    """
    Converts a letter grade to grade points, preferring the student's own
    grading scale over the canonical default map.

    Returns:
        - A float if the grade carries grade points.
        - None ONLY if the grade is an intentionally excluded code
          (I/P/NP/W/FRZ), or matches a scale row whose gpa_points is None
          by design.

    Raises:
        UnknownGradeError: if the grade is recognised by neither the scale
          nor GRADE_TO_POINTS. Never fabricates a substitute value.
    """
    if letter_grade is None:
        raise UnknownGradeError("")

    grade = letter_grade.strip().upper()
    if not grade:
        raise UnknownGradeError("")

    if grade in EXCLUDED_GRADE_CODES:
        return None

    for row in scale_rows or []:
        if (row.letter_grade or "").strip().upper() == grade:
            # gpa_points None here means this row is excluded by design.
            return row.gpa_points

    if grade in GRADE_TO_POINTS:
        return GRADE_TO_POINTS[grade]

    raise UnknownGradeError(letter_grade)


def match_scale_row(score: float, scale_rows: List[Any]) -> Any:
    """
    The scale row a score falls in: the highest minimum the score reaches.

    Maximums are ignored on purpose. Scales are printed as "90-92" and
    "93-100", so checking the maximum left 92.5 in no row at all.
    """
    reached = [
        row for row in scale_rows
        if row.min_percent is not None and score >= row.min_percent
    ]
    if not reached:
        raise ScoreOutOfRangeError(score)
    return max(reached, key=lambda r: r.min_percent)


def score_to_letter(score: float, scale_rows: List[Any]) -> str:
    """The letter for a score on the student's scale, or on the default one."""
    try:
        return match_scale_row(score, scale_rows).letter_grade
    except ScoreOutOfRangeError:
        return score_to_letter_grade_default(score)


def score_to_gpa(score: float, scale_rows: List[Any]) -> Optional[float]:
    """
    Finds the GPA points for a given score based on the user's grading scale.

    Returns:
        - A float GPA value if the score matches a scored row.
        - None ONLY if the score matches a row that is intentionally excluded
          from GPA calculations (row.gpa_points is None by design, e.g. an
          Incomplete/Withdrawn/Freeze band).

    Raises:
        ScoreOutOfRangeError: if the score is below every row. This is a
          data/config problem, not an exclusion, and must not be silently
          swallowed as a None.
    """
    if not scale_rows:
        return next((pts for _, low, pts in DEFAULT_SCALE if score >= low), 0.0)

    # gpa_points None here means the matched row is excluded by design
    # (e.g. an Incomplete/Withdrawn/Freeze band).
    return match_scale_row(score, scale_rows).gpa_points


def calculate_private_gpa(
    marks: List[Any],
    scale_rows: List[Any] = None,
    strict: bool = True,
) -> float:
    """
    PRIVATE PATHWAY: Calculate semester GPA for authenticated users.

    Requires marks to have verified or locked status (GPA_ELIGIBLE_STATUSES).
    Excludes draft/pending marks and non-numeric grade exclusions (I/W/FRZ).
    """
    return calculate_gpa(marks, scale_rows, strict=strict)


def calculate_private_cgpa(
    all_marks: List[Any],
    scale_rows: List[Any] = None,
    strict: bool = True,
) -> float:
    """
    PRIVATE PATHWAY: Calculate cumulative CGPA for authenticated users.

    Requires marks to have verified or locked status (GPA_ELIGIBLE_STATUSES).
    Excludes draft/pending marks and non-numeric grade exclusions (I/W/FRZ).
    """
    return calculate_cgpa(all_marks, scale_rows, strict=strict)


def calculate_gpa(
    marks: List[Any],
    scale_rows: List[Any] = None,
    strict: bool = True,
    retake_policy: Optional[str] = None,
) -> float:
    """
    Calculate GPA for a single semester.

    Includes 'verified' AND 'locked' marks (case-insensitive for
    compatibility) — locked marks belong to closed-out semesters and must
    still count toward GPA.

    Excludes marks whose grade is intentionally excluded from GPA
    (Incomplete/Withdrawn/Freeze), signaled by score_to_gpa returning None.

    Retaken courses are resolved first, per `retake_policy` (defaults to
    settings.RETAKE_POLICY). Applying it here means every GPA/CGPA path
    inherits it, since they all route through this function.
    """
    if scale_rows is None:
        scale_rows = []

    if retake_policy is None:
        try:
            from app.core.config import settings
            retake_policy = settings.RETAKE_POLICY
        except Exception:
            retake_policy = "best_of"

    marks = resolve_retakes(marks, scale_rows, retake_policy)

    eligible_marks = []
    for m in marks:
        # Support both 'status' and old 'verification_status' fields
        status_val = getattr(m, "status", None) or getattr(m, "verification_status", None) or ""
        if status_val.lower() not in GPA_ELIGIBLE_STATUSES:
            continue

        # An I/P/NP/W/FRZ mark carries no grade points no matter what
        # numeric score got stored alongside it. Guarding here (rather than
        # at each ingestion path) means transcript, OCR and manual entry are
        # all covered by one check.
        if is_excluded_grade(getattr(m, "letter_grade", None)):
            continue

        try:
            gp = score_to_gpa(m.score, scale_rows)
        except ScoreOutOfRangeError:
            if strict:
                raise
            continue

        if gp is not None:
            eligible_marks.append((gp, m.credit_hours))

    if not eligible_marks:
        return 0.0

    total_points = sum(gp * credits for gp, credits in eligible_marks)
    total_credits = sum(credits for gp, credits in eligible_marks)

    if total_credits == 0:
        return 0.0

    return round(total_points / total_credits, 2)


def calculate_cgpa(
    all_marks: List[Any],
    scale_rows: List[Any] = None,
    strict: bool = True,
    retake_policy: Optional[str] = None,
) -> float:
    """
    Calculate CGPA across all semesters.
    Includes 'verified' AND 'locked' marks. Excludes intentionally-excluded
    grade types (Incomplete/Withdrawn/Freeze) and attempts superseded by a
    retake — CGPA is the scope where both attempts of a retaken course are
    visible, so the replacement policy actually bites here.
    """
    return calculate_gpa(all_marks, scale_rows, strict=strict, retake_policy=retake_policy)


def get_cgpa_projection(
    target_cgpa: float,
    remaining_semesters: int,
    current_cgpa: float,
    completed_credits: float,
    scale_rows: List[Any] = None,
    remaining_credits: Optional[float] = None,
    credits_per_semester: float = DEFAULT_CREDITS_PER_SEMESTER,
) -> dict:
    """
    Calculate the required GPA in remaining semesters to achieve target CGPA.

    Args:
        remaining_credits: actual planned credit load for the remaining
            semesters (e.g. sum of `planned_courses.credit_hours`). If not
            supplied, falls back to `remaining_semesters * credits_per_semester`.
        credits_per_semester: only used as a fallback estimate when
            `remaining_credits` isn't provided — no longer hardcoded to 15.0.

    Returns a dict with:
        required_gpa: unrounded-precision GPA needed in remaining credits,
            rounded to 2 dp for display. None if there are no remaining
            credits to earn.
        achievable: whether required_gpa is reachable on the scale.
        already_exceeded: True if the target is already met or beaten with
            no further credits needed.
    """
    if remaining_credits is None:
        remaining_credits = remaining_semesters * credits_per_semester

    max_gpa = _max_grade_points(scale_rows)

    # No remaining credits to earn (e.g. graduating, or no more courses
    # planned) — achievability is just "did you already hit the target?"
    if remaining_semesters <= 0 or remaining_credits <= 0:
        already_exceeded = current_cgpa >= target_cgpa
        return {
            "required_gpa": None,
            "achievable": already_exceeded,
            "already_exceeded": already_exceeded,
        }

    total_credits = completed_credits + remaining_credits
    required_points = (target_cgpa * total_credits) - (current_cgpa * completed_credits)
    required_gpa_unrounded = required_points / remaining_credits

    # A negative required GPA means the target is already exceeded given
    # current standing — that's a success state, not "unachievable".
    already_exceeded = required_gpa_unrounded <= 0.0

    # Compare on the UNROUNDED value so a true 4.004 doesn't round down to
    # 4.0 and read as achievable when it technically isn't.
    achievable = already_exceeded or required_gpa_unrounded <= max_gpa

    # Round only for display — the achievability check above already used
    # the unrounded value, so a true 4.004 can't round down to a misleading
    # "achievable" 4.0.
    display_required_gpa = round(required_gpa_unrounded, 2)

    return {
        "required_gpa": display_required_gpa,
        "achievable": achievable,
        "already_exceeded": already_exceeded,
    }


def score_to_letter_grade_default(score: float) -> str:
    return next((letter for letter, low, _ in DEFAULT_SCALE if score >= low), "F")


def _score_to_gpa_for_scale(score: float, grading_scale: str, scale_rows: List[Any]) -> Optional[float]:
    """
    Single source of truth for turning a score into GPA points under any
    supported grading_scale, honoring the institution's actual scale_rows
    instead of always defaulting to the built-in 4.0 fallback.

    Returns None when the grade is intentionally excluded (never fabricates
    a substitute value like 0.0/F for an excluded grade).
    Propagates ScoreOutOfRangeError for genuine out-of-range scores.
    """
    if grading_scale == "percentage":
        return score

    gp_4_0 = score_to_gpa(score, scale_rows)
    if gp_4_0 is None:
        # Intentionally excluded grade — do NOT substitute 0.0/F. Preserve
        # the exclusion signal all the way through.
        return None

    if grading_scale == "5.0":
        return round(gp_4_0 * 1.25, 2)

    # "4.0" or any unrecognized scale name falls back to the 4.0 value as-is
    return gp_4_0


def calculate_gpa_from_courses(
    courses: List[Any],
    grading_scale: str = "4.0",
    scale_rows: List[Any] = None,
    require_verified_status: bool = False,
) -> float:
    """
    Secondary GPA calculation path used for course-level breakdowns/previews.

    IMPORTANT: this now shares scoring logic with score_to_gpa via
    _score_to_gpa_for_scale instead of maintaining an independent mapping,
    so it can no longer silently diverge from calculate_gpa/calculate_cgpa.

    Args:
        scale_rows: the institution's actual grading scale.
        require_verified_status: if True, only counts courses
            whose status is verified/locked. Default is False for course-level
            breakdowns/previews and public calculator usage where status is absent.
    """
    if scale_rows is None:
        scale_rows = []

    eligible_courses = []
    for c in courses:
        score = getattr(c, "score", None)
        if score is None and isinstance(c, dict):
            score = c.get("score", 0.0)
        credits = getattr(c, "credit_hours", None)
        if credits is None and isinstance(c, dict):
            credits = c.get("credit_hours", 0.0)

        if require_verified_status:
            status_val = getattr(c, "status", None)
            if status_val is None and isinstance(c, dict):
                status_val = c.get("status", "")
            status_val = (status_val or "").lower()
            if status_val and status_val not in GPA_ELIGIBLE_STATUSES:
                continue

        gp = _score_to_gpa_for_scale(score, grading_scale, scale_rows)

        if gp is not None:
            eligible_courses.append((gp, credits))

    if not eligible_courses:
        return 0.0

    total_points = sum(gp * credits for gp, credits in eligible_courses)
    total_credits = sum(credits for gp, credits in eligible_courses)

    if total_credits == 0:
        return 0.0

    return round(total_points / total_credits, 2)


def calculate_public_gpa(
    courses: List[Any],
    grading_scale: str = "4.0",
    scale_rows: List[Any] = None,
) -> dict:
    """
    PUBLIC PATHWAY: Calculate instant GPA for public / unauthenticated users.

    Accepts course inputs without requiring verification status.
    Returns calculated GPA, total credit hours, and detailed course breakdown.
    """
    gpa = calculate_gpa_from_courses(
        courses=courses,
        grading_scale=grading_scale,
        scale_rows=scale_rows,
        require_verified_status=False
    )

    total_credit_hours = sum(
        getattr(c, "credit_hours", None) or (c.get("credit_hours", 0.0) if isinstance(c, dict) else 0.0)
        for c in courses
    )

    breakdown = get_course_breakdown(
        courses=courses,
        grading_scale=grading_scale,
        scale_rows=scale_rows
    )

    return {
        "gpa": gpa,
        "total_credit_hours": total_credit_hours,
        "course_breakdown": breakdown
    }


def get_course_breakdown(
    courses: List[Any],
    grading_scale: str = "4.0",
    scale_rows: List[Any] = None,
) -> List[dict]:
    """
    Per-course breakdown for display. Shares scoring logic with
    calculate_gpa_from_courses via _score_to_gpa_for_scale.
    """
    if scale_rows is None:
        scale_rows = []

    breakdown = []
    for c in courses:
        score = getattr(c, "score", None)
        if score is None:
            score = c.get("score", 0.0)
        name = getattr(c, "course_name", None)
        if name is None:
            name = c.get("course_name", "")

        letter_grade = score_to_letter_grade_default(score)
        gp = _score_to_gpa_for_scale(score, grading_scale, scale_rows)

        breakdown.append({
            "course_name": name,
            "letter_grade": letter_grade,
            # "value" replaces the old overloaded "grade_points" field name,
            # since under grading_scale="percentage" this is a raw score,
            # not a GPA point value — keep the meaning unambiguous.
            "value": gp,
            "value_type": "gpa_points" if grading_scale != "percentage" else "percentage",
            # Kept for backward compatibility with existing callers.
            "grade_points": gp,
        })
    return breakdown

def _max_grade_points(scale_rows: List[Any] = None) -> float:
    """
    The highest grade points attainable on this student's scale. Falls back
    to 4.0 when no scale is configured. Shared by projection and impact so
    a 5.0-scale student isn't measured against a 4.0 ceiling in one place
    and a 5.0 ceiling in another.
    """
    if scale_rows:
        valid_points = [r.gpa_points for r in scale_rows if r.gpa_points is not None]
        if valid_points:
            return max(valid_points)
    return 4.0


class CourseImpact(TypedDict):
    course_id: str
    course_name: str
    semester: str
    credit_hours: float
    grade_points: float
    letter_grade: str
    impact_score: float
    rationale: str


def compute_course_impact(
    marks: List[Any],
    scale_rows: List[Any] = None,
    strict: bool = False,
) -> List[CourseImpact]:
    """
    Ranks GPA-eligible courses by how much each one costs the student's CGPA.

        impact_score = credit_hours * (max_gpa - grade_points) / total_credit_hours

    These sum to exactly (max_gpa - CGPA), so an impact_score reads directly
    as "this course costs you this many CGPA points versus a perfect record",
    and is also exactly the CGPA gain from lifting that course to the top
    grade. Pure function, no side effects.

    Exclusions (each one tested):
      - marks not in verified/locked status — draft/pending never counted.
      - I/P/NP/W/FRZ grade codes — no grade points to contribute.
      - scores matching a scale row that is excluded by design.
      - out-of-range scores, skipped unless strict=True (then they raise).

    Returns highest-impact (most GPA cost) first. Empty list when no
    eligible marks exist — never a divide-by-zero.
    """
    max_gpa = _max_grade_points(scale_rows)

    # A superseded attempt no longer affects the CGPA, so it must not appear
    # in the impact ranking either — telling a student to improve a grade
    # that has already been replaced is advice about a number that isn't
    # counted.
    try:
        from app.core.config import settings as _settings
        marks = resolve_retakes(marks, scale_rows, _settings.RETAKE_POLICY)
    except Exception:
        marks = resolve_retakes(marks, scale_rows, "best_of")

    scored = []
    for m in marks:
        status_val = getattr(m, "status", None) or getattr(m, "verification_status", None) or ""
        if status_val.lower() not in GPA_ELIGIBLE_STATUSES:
            continue

        letter = getattr(m, "letter_grade", None)
        if is_excluded_grade(letter):
            continue

        try:
            gp = score_to_gpa(m.score, scale_rows or [])
        except ScoreOutOfRangeError:
            if strict:
                raise
            continue

        if gp is None:
            continue

        credits = getattr(m, "credit_hours", 0.0) or 0.0
        if credits <= 0:
            continue

        scored.append((m, gp, credits, letter))

    total_credits = sum(c for _, _, c, _ in scored)
    if total_credits <= 0:
        return []

    impacts: List[CourseImpact] = []
    for m, gp, credits, letter in scored:
        impact = round(credits * (max_gpa - gp) / total_credits, 4)
        display_grade = letter or score_to_letter_grade_default(m.score)
        impacts.append(CourseImpact(
            course_id=str(getattr(m, "id", "") or ""),
            course_name=getattr(m, "course_name", "") or "",
            semester=getattr(m, "semester", "") or "",
            credit_hours=float(credits),
            grade_points=float(gp),
            letter_grade=display_grade,
            impact_score=impact,
            rationale=(
                f"{credits:g} credit hours at {display_grade} "
                f"costs you {impact:.2f} off your CGPA"
            ),
        ))

    impacts.sort(key=lambda i: i["impact_score"], reverse=True)
    return impacts


VALID_RETAKE_POLICIES = ("replace", "best_of", "all")


def resolve_retakes(
    marks: List[Any],
    scale_rows: List[Any] = None,
    policy: str = "best_of",
) -> List[Any]:
    """
    Applies the institution's grade-replacement policy to a list of marks,
    dropping attempts that no longer count.

    Policies:
      best_of  -> all linked attempts at a course are compared and the highest
                  score wins; ties keep the newest. Excluded-grade attempts
                  (I/P/NP/W) never win, since they carry no grade points.
      replace  -> the newer attempt wins; every earlier attempt in the chain
                  is dropped, even if the student did worse.
      all      -> nothing is dropped; every attempt counts (the behaviour
                  before retakes existed).

    Only verified/locked attempts take part: an unconfirmed retake must not
    replace a confirmed grade.

    Only supersedes attempts that are present in `marks`. A semester-GPA call
    passes one semester's marks, so a retake sitting in a later semester
    doesn't retroactively erase the original from that semester's own GPA —
    it only affects CGPA, where both attempts are in scope.

    Unknown policies fall back to "all" rather than silently dropping data.
    Pure function; never mutates its input.
    """
    if policy not in VALID_RETAKE_POLICIES or policy == "all":
        return list(marks)

    def is_confirmed(mark):
        status = getattr(mark, "status", None) or getattr(mark, "verification_status", None) or ""
        return status.lower() in GPA_ELIGIBLE_STATUSES

    superseded = set()

    if policy == "replace":
        superseded = {getattr(m, "retake_of_mark_id", None) for m in marks if is_confirmed(m)}
    else:
        def counts(mark):
            if not is_confirmed(mark) or is_excluded_grade(getattr(mark, "letter_grade", None)):
                return False
            try:
                return score_to_gpa(mark.score, scale_rows or []) is not None
            except ScoreOutOfRangeError:
                return False

        # Every linked attempt ends up in one shared list, oldest first,
        # however the links run (a chain, or two retakes of one original).
        attempts_of = {getattr(m, "id", None): [m] for m in marks}
        for m in marks:
            earlier = attempts_of.get(getattr(m, "retake_of_mark_id", None) or "")
            mine = attempts_of[getattr(m, "id", None)]
            if earlier is None or earlier is mine:
                continue
            earlier.extend(mine)
            for attempt in mine:
                attempts_of[attempt.id] = earlier

        for attempts in {id(a): a for a in attempts_of.values()}.values():
            graded = [a for a in attempts if counts(a)]
            if len(attempts) > 1 and graded:
                best = max(reversed(graded), key=lambda a: a.score)
                superseded.update(a.id for a in attempts if a is not best and is_confirmed(a))

    superseded.discard(None)
    if not superseded:
        return list(marks)
    return [m for m in marks if getattr(m, "id", None) not in superseded]
