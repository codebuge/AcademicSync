"""
Phase 0 regression tests: excluded grade codes (I/P/NP/W/FRZ) must never be
scored, and an unrecognised grade must never be silently fabricated.

The bug this guards: pdf_parser.map_grade_to_score fell through to a
hardcoded 70.0, so an Incomplete arrived in the marks table as a ~C+ and
quietly counted toward GPA.
"""
import pytest
from types import SimpleNamespace as NS

from app.services.calculations import (
    EXCLUDED_GRADE_CODES,
    GRADE_TO_POINTS,
    UnknownGradeError,
    calculate_gpa,
    compute_course_impact,
    is_excluded_grade,
    letter_to_grade_points,
)
from app.services.pdf_parser import map_grade_to_score, get_grade_points


def mark(name, score, credits, letter=None, status="verified", mark_id="m"):
    return NS(id=mark_id, course_name=name, semester="Fall 2025", score=score,
              credit_hours=credits, status=status, letter_grade=letter)


class TestExclusionSignal:
    @pytest.mark.parametrize("code", sorted(EXCLUDED_GRADE_CODES))
    def test_excluded_codes_have_no_grade_points(self, code):
        assert letter_to_grade_points(code) is None
        assert is_excluded_grade(code) is True
        # Case and whitespace must not defeat the check.
        assert is_excluded_grade(f"  {code.lower()} ") is True

    @pytest.mark.parametrize("code", sorted(EXCLUDED_GRADE_CODES))
    def test_excluded_codes_have_no_score(self, code):
        assert map_grade_to_score(code, []) is None

    def test_scored_letters_are_not_excluded(self):
        for letter, points in GRADE_TO_POINTS.items():
            assert is_excluded_grade(letter) is False
            assert letter_to_grade_points(letter) == points

    def test_none_letter_grade_is_not_excluded(self):
        # A manually entered mark has no letter grade; it must still be
        # scored from its numeric score rather than dropped.
        assert is_excluded_grade(None) is False
        assert is_excluded_grade("") is False
        assert calculate_gpa([mark("CS", 95.0, 3.0, letter=None)]) == 4.0


class TestUnknownGradeIsNotFabricated:
    def test_unknown_letter_raises_rather_than_returning_70(self):
        with pytest.raises(UnknownGradeError):
            map_grade_to_score("Z9", [])
        with pytest.raises(UnknownGradeError):
            letter_to_grade_points("Z9")

    def test_d_minus_maps_instead_of_falling_through(self):
        # D- was absent from the old default map and hit the 70.0 fallback,
        # turning a near-fail into a C+.
        score = map_grade_to_score("D-", [])
        assert score is not None
        assert score < 70.0

    def test_get_grade_points_keeps_default_for_unknown(self):
        assert get_grade_points("Z9", default_points=0.0) == 0.0
        assert get_grade_points("I") is None
        assert get_grade_points("B+") == GRADE_TO_POINTS["B+"]


class TestExcludedGradesStayOutOfGpa:
    def test_incomplete_does_not_count_even_with_a_stored_score(self):
        # The pre-fix path wrote score=70.0 on an Incomplete. Even if such a
        # row already exists in the database, the letter grade must keep it
        # out of the GPA.
        marks = [
            mark("CS", 95.0, 3.0, letter="A", mark_id="1"),
            mark("Stale Incomplete", 70.0, 3.0, letter="I", mark_id="2"),
        ]
        assert calculate_gpa(marks) == 4.0

    def test_withdrawn_does_not_count_as_an_f(self):
        marks = [
            mark("CS", 95.0, 3.0, letter="A", mark_id="1"),
            mark("Dropped", 0.0, 3.0, letter="W", mark_id="2"),
        ]
        # Counting W as an F would halve this to 2.0.
        assert calculate_gpa(marks) == 4.0

    def test_pass_grade_excluded_from_impact_ranking(self):
        marks = [
            mark("CS", 95.0, 3.0, letter="A", mark_id="1"),
            mark("Seminar", 0.0, 1.0, letter="P", mark_id="2"),
        ]
        impacts = compute_course_impact(marks)
        assert [i["course_name"] for i in impacts] == ["CS"]


class TestGradingScaleWins:
    def test_student_scale_overrides_default_map(self):
        row = NS(letter_grade="A-", min_percent=88.0, max_percent=92.0, gpa_points=3.9)
        # Default map says 3.7; this student's institution says 3.9.
        assert letter_to_grade_points("A-", [row]) == 3.9
        assert map_grade_to_score("A-", [row]) == 90.0

    def test_scale_row_marked_excluded_returns_none(self):
        row = NS(letter_grade="FRZ", min_percent=None, max_percent=None, gpa_points=None)
        assert letter_to_grade_points("FRZ", [row]) is None
        assert map_grade_to_score("FRZ", [row]) is None
