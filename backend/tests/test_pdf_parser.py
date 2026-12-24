import pytest
from app.services.pdf_parser import (
    get_grade_points, parse_transcript_pdf, map_grade_to_score,
    course_code_of, courses_match,
)
from app.db.models import User, Mark, Transcript, GradingScaleRow
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.session import Base

@pytest.fixture(scope="module")
def db():
    # SQLite memory engine for testing
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


class TestGetGradePoints:
    def test_a_plus(self):
        assert get_grade_points("A+") == 4.0

    def test_a(self):
        assert get_grade_points("A") == 4.0

    def test_a_minus(self):
        assert get_grade_points("A-") == 3.7

    def test_b_plus(self):
        assert get_grade_points("B+") == 3.3

    def test_b(self):
        assert get_grade_points("B") == 3.0

    def test_c(self):
        assert get_grade_points("C") == 2.0

    def test_d(self):
        assert get_grade_points("D") == 1.0

    def test_f(self):
        assert get_grade_points("F") == 0.0


class TestParseTranscriptPdf:
    def test_empty_bytes_returns_empty_list(self):
        result = parse_transcript_pdf(b"")
        assert result == []

    def test_invalid_pdf_returns_empty_list(self):
        result = parse_transcript_pdf(b"This is not a PDF file at all.")
        assert result == []

    def test_table_extraction_with_pdfplumber_mock(self, monkeypatch):
        class MockPage:
            def extract_text(self):
                return "Semester 1\nSpring 2023"

            def extract_tables(self):
                return [[
                    ["Course Code", "Course Title", "Obt. Marks", "Max Marks", "Cr. Hr", "Grade", "Grade Points"],
                    ["CSC103", "Programming Fundamentals", "59", "100", "3", "C-", "1.66"],
                    ["CSC104", "Object Oriented Programming(P)", "", "50", "1", "F", "0.00"],
                    ["MATH101", "Calculus and Analytical Geometry", "85", "100", "3", "A", "4.00"],
                    ["ENG101", "English Composition", "", "", "3", "", ""]  # Malformed row with missing grade
                ]]

        class MockPdf:
            pages = [MockPage()]
            def __enter__(self): return self
            def __exit__(self, *args): pass

        monkeypatch.setattr("pdfplumber.open", lambda *a, **kw: MockPdf())

        result = parse_transcript_pdf(b"dummy_pdf_content")
        assert len(result) == 1
        sem = result[0]
        assert "Semester 1" in sem["semester_name"]
        assert "Spring 2023" in sem["semester_name"]
        assert len(sem["courses"]) == 3
        assert sem["courses"][0]["course_name"] == "CSC103 - Programming Fundamentals"
        assert sem["courses"][0]["credit_hours"] == 3.0
        assert sem["courses"][0]["grade"] == "C-"
        assert sem["courses"][1]["course_name"] == "CSC104 - Object Oriented Programming(P)"
        assert sem["courses"][1]["grade"] == "F"
        assert len(sem["parse_warnings"]) == 1
        assert "ENG101" in sem["parse_warnings"][0]


class TestMapGradeToScore:
    def test_map_grade_to_score_custom_scale(self):
        scale_rows = [
            GradingScaleRow(min_percent=90.0, max_percent=100.0, letter_grade="A", gpa_points=4.0, sort_order=0),
            GradingScaleRow(min_percent=80.0, max_percent=89.9, letter_grade="B", gpa_points=3.0, sort_order=1)
        ]
        # Midpoint of 90 and 100 is 95
        assert map_grade_to_score("A", scale_rows) == 95.0
        # Midpoint of 80 and 89.9 is 84.95
        assert map_grade_to_score("B", scale_rows) == 84.95
        # Default fallback
        assert map_grade_to_score("C", scale_rows) == 75.0


class TestCourseMatching:
    """
    Reconciliation used to match on exact lowercased course name, so a
    student's "Data Structures" and the transcript's "DS101 - Data Structures"
    were treated as different courses and BOTH kept — double-counting the
    credit hours in their GPA.
    """

    def test_code_prefixed_transcript_name_matches_plain_entry(self):
        assert courses_match("Data Structures", "DS101 - Data Structures")
        assert courses_match("DS101 - Data Structures", "Data Structures")

    def test_same_code_matches_regardless_of_title(self):
        assert courses_match("DS101", "DS101 - Data Structures")
        assert courses_match("DS 101 - Data Struct.", "DS101 - Data Structures")

    def test_different_codes_never_match_even_with_the_same_title(self):
        # Two departments can run a course with the same name.
        assert not courses_match("CS101 - Programming", "EE101 - Programming")

    def test_different_courses_do_not_match(self):
        assert not courses_match("Data Structures", "Algorithms")

    def test_punctuation_and_spacing_are_ignored(self):
        assert courses_match("data  structures", "Data-Structures")

    def test_blank_names_do_not_match_everything(self):
        assert not courses_match("", "Data Structures")
        assert not courses_match(None, "Data Structures")

    def test_course_code_extraction(self):
        assert course_code_of("DS101 - Data Structures") == "DS101"
        assert course_code_of("DS 101 Data Structures") == "DS101"
        assert course_code_of("Data Structures") is None
