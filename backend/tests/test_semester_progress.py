"""Moving to the next semester, finishing planned courses, semester order, email reminders."""
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.db.models import AcademicGoal, Mark, Notification, PlannedCourse, User
from app.db.session import SessionLocal, engine, ensure_schema
from app.main import app
from app.send_reminders import send_reminders
from app.services.calculations import order_semesters

client = TestClient(app)


@pytest.fixture
def student(db_session):  # db_session: a fresh schema for each test
    user_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(User(id=user_id, email=f"{user_id}@example.com", current_semester=2))
        db.commit()
    token = jwt.encode({"sub": user_id}, settings.SUPABASE_JWT_SECRET, algorithm="HS256")
    return user_id, {"Authorization": f"Bearer {token}"}


def add(*rows):
    with SessionLocal() as db:
        db.add_all(rows)
        db.commit()


def mark(user_id, name, semester, **fields):
    return Mark(**{"student_id": user_id, "course_name": name, "semester": semester, "score": 80,
                   "credit_hours": 3, "letter_grade": "A-", "status": "verified", **fields})


def plan(user_id, name, semester, **fields):
    return PlannedCourse(student_id=user_id, course_name=name, semester=semester, credit_hours=3, **fields)


def semester(headers):
    return client.get("/api/users/me/semester", headers=headers).json()


def advance(headers):
    return client.patch("/api/users/me/semester", headers=headers)


# --- Next semester ---

def test_empty_semester_cannot_be_finished(student):
    user_id, headers = student
    add(mark(user_id, "Old", "Semester 1"))
    assert semester(headers)["ready"] is False
    blocked = advance(headers)
    assert blocked.status_code == 409
    assert "Semester 2" in blocked.json()["detail"]


def test_moves_on_once_every_course_has_a_grade(student):
    user_id, headers = student
    add(mark(user_id, "Physics", "Semester 2"), plan(user_id, "Algebra", "Semester 2"),
        plan(user_id, "Later", "Semester 3"), plan(user_id, "Skipped", "Semester 2", status="dropped"))
    assert semester(headers)["missing"] == ["Algebra"]
    assert advance(headers).status_code == 409

    # Typed on the marks page, with its course code: still the same course.
    add(mark(user_id, "MA101 - Algebra", "Semester 2"))
    assert semester(headers)["ready"] is True
    assert advance(headers).json()["current_semester"] == 3
    # A second click finds an unfinished semester 3 and stops.
    assert advance(headers).status_code == 409


def test_unconfirmed_mark_blocks(student):
    user_id, headers = student
    add(mark(user_id, "Physics", "Semester 2", status="pending_verification"))
    assert "Physics" in advance(headers).json()["detail"]


def test_dated_semester_names(student):
    user_id, headers = student
    add(mark(user_id, "One", "Fall 2025"))
    assert advance(headers).status_code == 409  # only one semester so far, student is in the 2nd
    add(mark(user_id, "Two", "Spring 2026"))
    assert semester(headers)["label"] == "Spring 2026"
    assert advance(headers).status_code == 200


def test_later_numbered_semester_does_not_count_as_this_one(student):
    user_id, headers = student
    add(mark(user_id, "One", "Semester 1"), mark(user_id, "Three", "Semester 3"))
    assert semester(headers)["ready"] is False


def test_last_semester(student):
    user_id, headers = student
    add(mark(user_id, "Thesis", "Semester 12"))
    client.patch("/api/users/me/semester", json={"current_semester": 12}, headers=headers)
    assert advance(headers).status_code == 409


# --- Planned course -> mark ---

def test_finished_course_becomes_a_mark_once(student):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2"))
    url = f"/api/planned-courses/{client.get('/api/planned-courses', headers=headers).json()[0]['id']}/complete"

    assert client.post(url, json={"score": 101}, headers=headers).status_code == 422
    created = client.post(url, json={"score": 76}, headers=headers)
    assert created.status_code == 201
    assert (created.json()["semester"], created.json()["credit_hours"], created.json()["letter_grade"]) == ("Semester 2", 3, "B+")
    assert client.post(url, json={"score": 76}, headers=headers).status_code == 409
    assert len(client.get("/api/marks", headers=headers).json()) == 1
    assert advance(headers).status_code == 200


def test_course_already_in_marks_is_not_added_twice(student):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2"), mark(user_id, "algebra", "Semester 2"))
    course = client.get("/api/planned-courses", headers=headers).json()[0]["id"]
    assert client.post(f"/api/planned-courses/{course}/complete", json={"score": 76}, headers=headers).status_code == 409


def test_cannot_complete_another_students_course(student):
    user_id, headers = student
    add(User(id="other", email="other@example.com"))
    add(plan("other", "Algebra", "Semester 2", id="theirs"))
    assert client.post("/api/planned-courses/theirs/complete", json={"score": 76}, headers=headers).status_code == 404


# --- Course marks during the semester ---

def test_course_parts_are_saved(student):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2", id="algebra"))
    assert client.get("/api/planned-courses", headers=headers).json()[0]["parts"] == []

    parts = [{"name": "Quiz 1", "weight": 10, "score": 17, "out_of": 20, "due": None},
             {"name": "Final", "weight": 90, "score": None, "out_of": 100, "due": "2026-06-01"}]
    assert client.patch("/api/planned-courses/algebra", json={"parts": parts}, headers=headers).status_code == 200
    # An unrelated edit leaves them alone.
    client.patch("/api/planned-courses/algebra", json={"credit_hours": 4}, headers=headers)
    assert client.get("/api/planned-courses", headers=headers).json()[0]["parts"] == parts
    # They are not a mark until the course is finished.
    assert client.get("/api/marks", headers=headers).json() == []
    assert client.patch("/api/planned-courses/algebra", json={"parts": []}, headers=headers).json()["parts"] == []


@pytest.mark.parametrize("parts", [
    [{"name": "A", "weight": 60}, {"name": "B", "weight": 41}],
    [{"name": "A", "weight": 0}],
    [{"name": "", "weight": 10}],
    [{"name": "A", "weight": 10, "score": 21, "out_of": 20}],
    [{"name": "A", "weight": 10, "score": -1}],
])
def test_bad_course_parts_are_refused(student, parts):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2", id="algebra"))
    assert client.patch("/api/planned-courses/algebra", json={"parts": parts}, headers=headers).status_code == 422


def test_cannot_edit_another_students_course_parts(student):
    _, headers = student
    add(User(id="other", email="other@example.com"))
    add(plan("other", "Algebra", "Semester 2", id="theirs"))
    assert client.patch("/api/planned-courses/theirs", json={"parts": []}, headers=headers).status_code == 404


def test_parts_column_is_added_to_an_existing_database(db_session):
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE planned_courses DROP COLUMN parts"))
        conn.execute(text("INSERT INTO users (id, email, role, current_semester) VALUES ('old', 'old@example.com', 'student', 2)"))
        conn.execute(text("INSERT INTO planned_courses (id, student_id, semester, course_name, credit_hours, status) "
                          "VALUES ('c', 'old', 'Semester 2', 'Algebra', 3, 'planned')"))
    ensure_schema()
    with SessionLocal() as db:
        assert db.get(PlannedCourse, "c").parts == []


# --- Semester order ---

@pytest.mark.parametrize("entered, expected", [
    (["Fall 2026", "Spring 2026", "Fall 2025"], ["Fall 2025", "Spring 2026", "Fall 2026"]),
    (["Semester 10", "Semester 2", "Semester 1"], ["Semester 1", "Semester 2", "Semester 10"]),
    (["Autumn 2025", "Summer 2025", "Winter 2025"], ["Winter 2025", "Summer 2025", "Autumn 2025"]),
    (["Semester 2", "Fall 2025"], ["Semester 2", "Fall 2025"]),  # not comparable: as entered
    (["Zeta", "Alpha"], ["Zeta", "Alpha"]),
])
def test_order_semesters(entered, expected):
    start = datetime(2026, 1, 1)
    rows = [SimpleNamespace(semester=s, created_at=start + timedelta(days=i)) for i, s in enumerate(entered)]
    assert order_semesters(rows) == expected


def test_every_trend_uses_semester_order(student):
    user_id, headers = student
    add(mark(user_id, "New", "Fall 2026"))
    add(mark(user_id, "Old", "Spring 2026"))
    expected = ["Spring 2026", "Fall 2026"]
    get = lambda path: client.get(path, headers=headers).json()
    assert [s["semester"] for s in get("/api/gpa/history")["semesters"]] == expected
    assert [s["semester"] for s in get("/api/dashboard/summary")["gpa_trend"]] == expected
    assert [s["semester"] for s in get("/api/gpa_history")] == expected
    assert [s["semester_name"] for s in get("/api/analysis")["semesters_performance"]] == expected


# --- Email reminders ---

class FakeSmtp:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], fail_for

    def send_message(self, message):
        if message["To"] in self.fail_for:
            raise ValueError("bad address")
        self.sent.append(message)


def run(smtp):
    with SessionLocal() as db:
        return send_reminders(db, smtp)


@pytest.fixture
def smtp_settings(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "mail.example.com")
    monkeypatch.setattr(settings, "EMAIL_FROM", "reminders@example.com")


def test_reminders_are_off_until_turned_on(student, smtp_settings, monkeypatch):
    _, headers = student
    assert client.get("/api/users/me", headers=headers).json()["email_reminders"] is False
    turn_on = lambda: client.patch("/api/users/me", json={"email_reminders": True}, headers=headers)
    assert turn_on().json()["email_reminders"] is True
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    assert turn_on().status_code == 503
    off = client.patch("/api/users/me", json={"email_reminders": False}, headers=headers)
    assert off.json()["email_reminders"] is False


def test_goal_alert_is_emailed_once_and_one_failure_does_not_stop_others(db_session, smtp_settings):
    for name, wants in (("on", True), ("off", False), ("broken", True)):
        add(User(id=name, email=f"{name}@example.com", email_reminders=wants, current_semester=1))
        add(mark(name, "Weak", "Semester 1", score=55, letter_grade="D+"), plan(name, "Next", "Semester 2"),
            AcademicGoal(student_id=name, target_gpa=3.9, target_type="cumulative"))

    smtp = FakeSmtp(fail_for={"broken@example.com"})
    assert run(smtp) == (1, 1)
    assert smtp.sent[0]["To"] == "on@example.com"
    assert "3.9" in smtp.sent[0].get_content()

    again = FakeSmtp()
    assert run(again) == (1, 0)  # only the one that failed
    assert again.sent[0]["To"] == "broken@example.com"


def in_days(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).date().isoformat()


def work(name, due, **fields):
    return {"name": name, "weight": 10, "score": None, "out_of": 100, "due": due, **fields}


def test_dates_are_reminded_in_the_app(student):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2", id="algebra"), plan(user_id, "Dropped", "Semester 2", status="dropped",
        parts=[work("Quiz", in_days(1))]))

    def save(*parts):
        assert client.patch("/api/planned-courses/algebra", json={"parts": parts}, headers=headers).status_code == 200

    def unread():
        feed = client.get("/api/notifications?unread_only=true", headers=headers).json()
        return sorted(n["payload"]["message"].split(" on ")[0] for n in feed if n["type"] == "due_soon")

    save(work("Today", in_days(0)), work("Midterm", in_days(3)), work("Later", in_days(4)), work("Past", in_days(-1)),
         work("Graded", in_days(1), score=80), work("Undated", None))
    assert unread() == ["Algebra: Midterm", "Algebra: Today"]
    assert unread() == ["Algebra: Midterm", "Algebra: Today"]  # not repeated
    save(work("Midterm", in_days(1)), work("Today", in_days(0), score=90))  # moved closer; graded
    assert unread() == ["Algebra: Midterm"]
    save()
    assert unread() == []
    assert client.patch("/api/planned-courses/algebra", json={"parts": [work("X", "soon")]}, headers=headers).status_code == 422


def test_dates_are_emailed_once_and_only_while_they_hold(student, smtp_settings):
    user_id, headers = student
    add(plan(user_id, "Algebra", "Semester 2", id="algebra", parts=[work("Midterm", in_days(3)), work("Quiz", in_days(1))]))
    with SessionLocal() as db:
        db.get(User, user_id).email_reminders = True
        db.commit()
    client.get("/api/notifications", headers=headers)  # seen in the app first: still emailed
    client.patch("/api/planned-courses/algebra", json={"parts": [work("Midterm", in_days(3)), work("Quiz", in_days(1), score=70)]},
                 headers=headers)
    smtp = FakeSmtp()
    assert run(smtp) == (1, 0)
    body = smtp.sent[0].get_content()
    assert "Algebra: Midterm on " in body and "Quiz" not in body
    assert run(FakeSmtp()) == (0, 0)
    # The day before, a second reminder goes out.
    client.patch("/api/planned-courses/algebra", json={"parts": [work("Midterm", in_days(1))]}, headers=headers)
    assert run(FakeSmtp()) == (1, 0)


def test_missing_grades_are_emailed_only_when_overdue_and_still_missing(student, smtp_settings):
    user_id, _ = student
    add(plan(user_id, "Algebra", "Semester 2"), plan(user_id, "Future", "Semester 3"))
    with SessionLocal() as db:
        db.get(User, user_id).email_reminders = True
        db.commit()
    assert run(FakeSmtp()) == (0, 0)  # just planned

    with SessionLocal() as db:
        db.query(Notification).update({"created_at": datetime.now(timezone.utc) - timedelta(days=100)})
        db.commit()
    smtp = FakeSmtp()
    assert run(smtp) == (1, 0)
    assert "Semester 2" in smtp.sent[0].get_content() and "Semester 3" not in smtp.sent[0].get_content()

    with SessionLocal() as db:
        db.query(Notification).update({"emailed_at": None})
        db.commit()
    add(mark(user_id, "Algebra", "Semester 2"))
    assert run(FakeSmtp()) == (0, 0)
