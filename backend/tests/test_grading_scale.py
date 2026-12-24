"""Editing the grading scale, and what that does to marks already saved."""
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.models import GradingScaleRow, Mark, User
from app.db.session import SessionLocal
from app.main import app

client = TestClient(app)


def row(letter, low, points):
    return {"letter_grade": letter, "min_percent": low, "gpa_points": points}


SIMPLE = [row("A", 90, 4.0), row("B", 70, 3.0), row("F", 0, 0.0)]


@pytest.fixture
def student(db_session):  # db_session: a fresh schema for each test
    user_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(User(id=user_id, email=f"{user_id}@example.com", current_semester=2))
        db.commit()
    token = jwt.encode({"sub": user_id}, settings.SUPABASE_JWT_SECRET, algorithm="HS256")
    return user_id, {"Authorization": f"Bearer {token}"}


def save(headers, rows):
    return client.put("/api/grading-scale", json={"rows": rows}, headers=headers)


def add(user_id, **fields):
    with SessionLocal() as db:
        db.add(Mark(student_id=user_id, course_name="C", semester="Fall 2025",
                         credit_hours=3, status="verified", **fields))
        db.commit()


def test_default_until_saved_then_returns_saved_rows_in_order(student):
    _, headers = student
    assert client.get("/api/grading-scale", headers=headers).json()["is_default"] is True

    assert save(headers, SIMPLE[::-1]).status_code == 200
    save(headers, SIMPLE)  # a second save replaces, never appends
    assert client.get("/api/grading-scale", headers=headers).json() == {"rows": SIMPLE, "is_default": False}


def test_saving_updates_existing_marks(student):
    user_id, headers = student
    add(user_id, score=72, letter_grade="B", source="manual")
    add(user_id, score=85, letter_grade="B", source="transcript")
    add(user_id, score=0, letter_grade="W", source="transcript")

    save(headers, [row("A", 80, 4.0), row("B", 75, 3.0), row("C", 60, 2.0), row("F", 0, 0.0)])

    marks = client.get("/api/marks", headers=headers).json()
    assert {(m["source"], m["score"], m["letter_grade"]) for m in marks} == {
        ("manual", 72, "C"),          # score is the student's; letter follows
        ("transcript", 77.5, "B"),    # letter is official; score follows
        ("transcript", 0, "W"),
    }
    assert client.get("/api/cgpa", headers=headers).json()["cgpa"] == 2.5


def test_score_between_printed_bands_still_counts(student):
    user_id, headers = student
    with SessionLocal() as db:
        for i, (low, high, letter, points) in enumerate(
            [(93, 100, "A", 4.0), (90, 92, "A-", 3.7), (0, 89, "F", 0.0)]
        ):
            db.add(GradingScaleRow(user_id=user_id, min_percent=low, max_percent=high,
                                   letter_grade=letter, gpa_points=points, sort_order=i))
        db.commit()
    mark = client.post("/api/marks", headers=headers, json={
        "course_name": "C", "score": 92.5, "semester": "Fall 2025", "credit_hours": 3}).json()
    assert mark["letter_grade"] == "A-"
    assert client.get("/api/cgpa", headers=headers).json()["cgpa"] == 3.7


@pytest.mark.parametrize("rows", [
    [],
    [row("A", 90, 4.0)],
    [row("A", 90, 4.0), row("a ", 50, 3.0), row("F", 0, 0.0)],
    [row("A", 0, 4.0), row("F", 0, 0.0)],
    [row("A", 90, 9.0), row("F", 0, 0.0)],
    [row("A", 90, 4.0), row("W", 0, 0.0)],
], ids=["empty", "no-zero-row", "duplicate-letter", "duplicate-start", "points-too-high", "excluded-code"])
def test_bad_scale_is_refused_and_keeps_the_old_one(student, rows):
    _, headers = student
    save(headers, SIMPLE)
    assert save(headers, rows).status_code == 422
    assert client.get("/api/grading-scale", headers=headers).json()["rows"] == SIMPLE


def test_scale_is_private_and_keeps_excluded_rows(student):
    user_id, headers = student
    other = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(User(id=other, email=f"{other}@example.com"))
        db.flush()
        db.add(GradingScaleRow(user_id=other, min_percent=0, letter_grade="X", gpa_points=1, sort_order=0))
        db.add(GradingScaleRow(user_id=user_id, letter_grade="I", sort_order=0))
        db.commit()
    save(headers, SIMPLE)
    with SessionLocal() as db:
        letters = lambda uid: {r.letter_grade for r in db.query(GradingScaleRow).filter_by(user_id=uid)}
        assert letters(other) == {"X"}
        assert letters(user_id) == {"A", "B", "F", "I"}
