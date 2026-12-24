import io
import re
from typing import List, Dict, Any, Optional
import fitz  # PyMuPDF
import pdfplumber
from datetime import datetime
from sqlalchemy.orm import Session
from app.db.models import Mark, User, Transcript, GradingScaleRow
# Single source of truth for grade scoring — this module no longer keeps its
# own GRADE_TO_POINTS copy, which used to drift from calculations.py.
from app.services.calculations import (
    GRADE_TO_POINTS,
    EXCLUDED_GRADE_CODES,
    UnknownGradeError,
    letter_to_grade_points,
)


def get_grade_points(grade: str, default_points: float = 0.0) -> Optional[float]:
    """
    Grade points for a letter grade.

    Returns None for intentionally excluded codes (I/P/NP/W/FRZ) — these
    have no grade points and must not be collapsed to 0.0/F. Unrecognised
    grades fall back to `default_points` for backward compatibility with
    existing callers.
    """
    try:
        return letter_to_grade_points(grade)
    except UnknownGradeError:
        return default_points

def parse_transcript_pdf(file_bytes: bytes) -> List[Dict[str, Any]]:
    """
    Parses a transcript PDF.
    Primary path: pdfplumber table extraction (extract_tables).
    Fallback path: PyMuPDF line text parsing if no table courses are found.
    """
    if not file_bytes:
        return []

    semesters: List[Dict[str, Any]] = []
    current_semester: Optional[Dict[str, Any]] = None

    semester_regex = re.compile(
        r"\b(Fall|Spring|Summer|Winter|Semester|Term)\s+(\d{4}|\d|[I|V|X]+)\b",
        re.IGNORECASE
    )
    course_code_regex = re.compile(
        r"\b([A-Z]{2,5}\s*\d{3,4}[A-Z]?(?:\([A-Z0-9]+\))?)\b",
        re.IGNORECASE
    )
    grade_regex = re.compile(
        r"^(?:[A-F][+-]?|I|P|NP|W)$",
        re.IGNORECASE
    )

    def add_semester_header(header_str: str):
        nonlocal current_semester
        header_clean = header_str.strip()
        if not header_clean:
            return
        
        sem_matches = list(semester_regex.finditer(header_clean))
        if not sem_matches:
            return

        for sem_match in sem_matches:
            name = f"{sem_match.group(1).capitalize()} {sem_match.group(2)}"
            # ponytail: merge sequential/split semester headings (e.g. "Semester 1" + "Spring 2023")
            if current_semester and not current_semester["courses"]:
                if name.lower() not in current_semester["semester_name"].lower():
                    current_semester["semester_name"] = f"{current_semester['semester_name']} {name}"
            else:
                current_semester = {
                    "semester_name": name,
                    "courses": [],
                    "parse_warnings": []
                }
                semesters.append(current_semester)

    # 1. Primary path: pdfplumber extract_tables
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                
                # Extract potential semester headings from page text lines
                for line in page_text.split("\n"):
                    if semester_regex.search(line) and not course_code_regex.search(line):
                        add_semester_header(line)

                tables = page.extract_tables() or []
                for table in tables:
                    for row in table:
                        if not row:
                            continue
                        cells = [str(c).strip() if c is not None else "" for c in row]
                        row_str = " ".join(cells)
                        if not row_str.strip():
                            continue

                        # Check if row is a semester header cell/row
                        if semester_regex.search(row_str) and not any(course_code_regex.search(c) for c in cells):
                            add_semester_header(row_str)
                            continue

                        # Skip header rows
                        if any(h in row_str.lower() for h in ["course code", "obt. marks", "max. marks", "grade points"]):
                            continue

                        # Identify course code in row
                        code_match = None
                        code_idx = -1
                        for i, cell in enumerate(cells):
                            m = course_code_regex.search(cell)
                            if m:
                                code_match = m
                                code_idx = i
                                break

                        if not code_match:
                            continue

                        raw_code = code_match.group(1).upper()
                        # ponytail: normalize whitespace in course code
                        course_code = re.sub(r"\s+", "", raw_code)

                        title = ""
                        credit_hours: Optional[float] = None
                        grade: Optional[str] = None

                        # Locate grade cell and credit hours cell
                        for i, cell in enumerate(cells):
                            if not cell or i == code_idx:
                                continue
                            
                            if grade is None and grade_regex.match(cell):
                                grade = cell.upper()
                                continue

                            # Try parsing float for credit hours
                            try:
                                val = float(cell)
                                # Credit hours are typically between 0.5 and 10.0
                                if credit_hours is None and 0.5 <= val <= 10.0:
                                    credit_hours = val
                                    continue
                            except ValueError:
                                pass

                            if not title and not grade_regex.match(cell) and not cell.replace(".", "", 1).isdigit():
                                title = cell

                        # Required fields validation
                        if credit_hours is None or grade is None:
                            warning_msg = f"Skipped malformed course row '{row_str}': missing credit hours or grade"
                            if current_semester:
                                current_semester["parse_warnings"].append(warning_msg)
                            continue

                        course_name = f"{course_code} - {title}" if title else course_code
                        course_data = {
                            "course_name": course_name,
                            "credit_hours": credit_hours,
                            "grade": grade
                        }

                        if current_semester is None:
                            current_semester = {
                                "semester_name": "Parsed Semester 1",
                                "courses": [],
                                "parse_warnings": []
                            }
                            semesters.append(current_semester)

                        current_semester["courses"].append(course_data)
    except Exception as e:
        print(f"pdfplumber table extraction error: {str(e)}")

    # 2. Fallback path: PyMuPDF text extraction if no tabular courses extracted
    if not any(s["courses"] for s in semesters):
        semesters = []
        current_semester = None
        text = ""
        try:
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            for page in doc:
                text += page.get_text() + "\n"
            doc.close()
        except Exception as e:
            print(f"PyMuPDF text extraction failed: {str(e)}")

        if text.strip():
            lines = text.split("\n")
            course_line_regex = re.compile(
                r"\b([A-Z]{2,5}\s*\d{3,4}[A-Z]?)\b\s+(.*?)\s+\b(\d+(?:\.\d+)?)\b\s+\b([A-F][+-]?|I|P|NP|W)\b",
                re.IGNORECASE
            )
            for line in lines:
                line = line.strip()
                if not line:
                    continue

                sem_match = semester_regex.search(line)
                if sem_match:
                    name = f"{sem_match.group(1).capitalize()} {sem_match.group(2)}"
                    if current_semester and not current_semester["courses"]:
                        current_semester["semester_name"] = f"{current_semester['semester_name']} {name}"
                    else:
                        current_semester = {"semester_name": name, "courses": [], "parse_warnings": []}
                        semesters.append(current_semester)
                    continue

                course_match = course_line_regex.search(line)
                if course_match:
                    course_code = course_match.group(1).upper().replace(" ", "")
                    course_title = course_match.group(2).strip()
                    cr = float(course_match.group(3))
                    gr = course_match.group(4).upper()

                    c_data = {
                        "course_name": f"{course_code} - {course_title}" if course_title else course_code,
                        "credit_hours": cr,
                        "grade": gr
                    }
                    if current_semester is None:
                        current_semester = {"semester_name": "Parsed Semester 1", "courses": [], "parse_warnings": []}
                        semesters.append(current_semester)
                    current_semester["courses"].append(c_data)

    # Clean up empty semester blocks
    semesters = [s for s in semesters if s["courses"]]
    return semesters


# Representative midpoint score per letter grade, used only when the student
# has no grading-scale row for that letter. Covers exactly the letters in
# GRADE_TO_POINTS, so anything outside both is a genuine unknown.
DEFAULT_GRADE_MIDPOINTS = {
    "A+": 98.0, "A": 95.0, "A-": 91.0,
    "B+": 88.0, "B": 85.0, "B-": 81.0,
    "C+": 78.0, "C": 75.0, "C-": 71.0,
    "D+": 68.0, "D": 65.0, "D-": 62.0,
    "F": 50.0,
}


def map_grade_to_score(grade: str, scale_rows: List[GradingScaleRow]) -> Optional[float]:
    """
    Finds a midpoint score corresponding to a letter grade in the user's scale.

    Returns:
        - A float midpoint score for a letter grade that carries grade points.
        - None for an intentionally excluded code (I/P/NP/W/FRZ). These
          appear on transcripts but have no numeric score; callers must
          record the letter grade and leave the course out of GPA rather
          than inventing a score for it.

    Raises:
        UnknownGradeError: for a grade recognised by neither the student's
          scale nor the default map. Previously this fell through to a
          fabricated 70.0, silently turning an unparseable grade into a C+.
    """
    if grade is None:
        raise UnknownGradeError("")

    grade_clean = grade.strip().upper()
    if grade_clean in EXCLUDED_GRADE_CODES:
        return None

    for row in scale_rows or []:
        if (row.letter_grade or "").strip().upper() == grade_clean:
            if row.gpa_points is None:
                # Scale row marked as excluded by design.
                return None
            min_p = row.min_percent
            if min_p is None:
                break
            max_p = row.max_percent if row.max_percent is not None else 100.0
            return (min_p + max_p) / 2.0

    if grade_clean in DEFAULT_GRADE_MIDPOINTS:
        return DEFAULT_GRADE_MIDPOINTS[grade_clean]

    raise UnknownGradeError(grade)


COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5})\s*(\d{3,4}[A-Z]?)\b", re.IGNORECASE)


def course_code_of(course_name: str) -> Optional[str]:
    """The course code in a name ('DS101 - Data Structures' -> 'DS101'), or None."""
    m = COURSE_CODE_RE.search(course_name or "")
    return (m.group(1) + m.group(2)).upper() if m else None


def course_match_keys(course_name: str) -> set:
    """
    Keys a course can be recognised by: its code, and its title with
    punctuation and spacing stripped.
    """
    name = (course_name or "").strip()
    keys = set()
    m = COURSE_CODE_RE.search(name)
    if m:
        keys.add((m.group(1) + m.group(2)).upper())
        name = name[m.end():]
    title = re.sub(r"[^a-z0-9]", "", name.lower())
    if title:
        keys.add(title)
    return keys


def courses_match(a: str, b: str) -> bool:
    """
    Whether two course names refer to the same course.

    Students type "Data Structures"; transcripts say "DS101 - Data Structures".
    Exact-name matching missed that and inserted a second row for a course the
    student already had, double-counting its credit hours in their GPA.

    When both names carry a course code, the codes decide — so "CS101 -
    Programming" and "EE101 - Programming" stay distinct despite the shared
    title. Otherwise any shared key matches.
    """
    code_a, code_b = course_code_of(a), course_code_of(b)
    if code_a and code_b:
        return code_a == code_b
    return bool(course_match_keys(a) & course_match_keys(b))
