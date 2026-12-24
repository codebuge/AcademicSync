"""
Tests for the AI Academic Planning & GPA Prediction module (phases 1-5).

Covers each phase's acceptance criteria from phase.md:
  Phase 1 - cross-student isolation; scenario math vs a hand-calculated transcript.
  Phase 2 - /simulate never touches `marks`; course-load badge.
  Phase 3 - notification idempotency; at-risk alert in the same request cycle
            as the triggering mark write.
  Phase 4 - coach fail-closed behaviour and the numeric-validation gate,
            including the adversarial unachievable-goal case.
  Phase 5 - dashboard summary shape, freshness after a new grade.
"""
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.models import Base, GradingScaleRow, Mark, Notification, User
from app.db.session import get_db
from app.main import app
from app.services import coach


# --- fixtures ---------------------------------------------------------------

@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    """
    File-backed SQLite so the app's request thread and the test thread share
    one database. An in-memory SQLite gives each thread its own.
    """
    db_path = tmp_path_factory.mktemp("planning") / "planning.db"
    eng = create_engine(
        "sqlite:///" + str(db_path).replace("\\", "/"),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def Session(engine):
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture(scope="module")
def client(engine, Session):
    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_user(Session, email, semester=3):
    db = Session()
    user = User(id=str(uuid.uuid4()), email=email, role="student", current_semester=semester)
    db.add(user)
    db.commit()
    user_id = user.id
    db.close()
    return user_id


def token_for(user_id):
    """A real signed JWT — the auth path under test, not a bypass."""
    secret = settings.SUPABASE_JWT_SECRET or settings.SECRET_KEY
    return jwt.encode({"sub": user_id}, secret, algorithm="HS256")


def auth(user_id):
    return {"Authorization": "Bearer " + token_for(user_id)}


def add_mark(Session, student_id, course, score, credits, semester="Fall 2024",
             letter=None, status="verified"):
    db = Session()
    m = Mark(
        id=str(uuid.uuid4()), student_id=student_id, course_name=course,
        score=score, max_score=100.0, semester=semester, credit_hours=credits,
        letter_grade=letter, status=status, source="manual",
    )
    db.add(m)
    db.commit()
    mark_id = m.id
    db.close()
    return mark_id


@pytest.fixture(scope="module")
def student_a(Session):
    return make_user(Session, "planning-a@test.com")


@pytest.fixture(scope="module")
def student_b(Session):
    return make_user(Session, "planning-b@test.com")


# --- Phase 1: goals, projections, isolation ---------------------------------

class TestGoalCrud:
    def test_create_and_read_goal(self, client, student_a):
        res = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 3.5, "target_type": "cumulative",
        })
        assert res.status_code == 201, res.text
        goal = res.json()
        assert goal["target_gpa"] == 3.5
        assert goal["student_id"] == student_a

        read = client.get("/api/goals/" + goal["id"], headers=auth(student_a))
        assert read.status_code == 200
        assert read.json()["id"] == goal["id"]

    def test_semester_goal_requires_a_semester(self, client, student_a):
        res = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 3.5, "target_type": "semester",
        })
        assert res.status_code == 422

    def test_target_above_scale_maximum_rejected(self, client, student_a):
        res = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 4.5, "target_type": "cumulative",
        })
        assert res.status_code == 422

    def test_unauthenticated_request_rejected(self, client):
        assert client.get("/api/goals").status_code == 401


class TestCrossStudentIsolation:
    """
    phase.md Phase 1 acceptance: student A cannot read or write student B's
    rows via direct API calls, tested with two seeded accounts.
    """

    def test_student_cannot_read_another_students_goal(self, client, student_a, student_b):
        created = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 3.8, "target_type": "cumulative",
        }).json()

        res = client.get("/api/goals/" + created["id"], headers=auth(student_b))
        assert res.status_code == 404
        assert created["id"] not in res.text

    def test_student_cannot_delete_another_students_goal(self, client, student_a, student_b):
        created = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 3.9, "target_type": "cumulative",
        }).json()

        assert client.delete("/api/goals/" + created["id"], headers=auth(student_b)).status_code == 404
        # Still there for its owner.
        assert client.get("/api/goals/" + created["id"], headers=auth(student_a)).status_code == 200

    def test_goal_list_is_scoped_to_owner(self, client, student_a, student_b):
        a_ids = {g["id"] for g in client.get("/api/goals", headers=auth(student_a)).json()}
        b_ids = {g["id"] for g in client.get("/api/goals", headers=auth(student_b)).json()}
        assert a_ids and not (a_ids & b_ids)

    def test_student_cannot_project_another_students_goal(self, client, student_a, student_b):
        created = client.post("/api/goals", headers=auth(student_a), json={
            "target_gpa": 3.2, "target_type": "cumulative",
        }).json()
        res = client.post("/api/goals/" + created["id"] + "/projection", headers=auth(student_b))
        assert res.status_code == 404

    def test_student_cannot_touch_another_students_planned_course(self, client, student_a, student_b):
        course = client.post("/api/planned-courses", headers=auth(student_a), json={
            "semester": "Spring 2026", "course_name": "Private Course", "credit_hours": 3.0,
        }).json()

        assert client.patch(
            "/api/planned-courses/" + course["id"], headers=auth(student_b),
            json={"course_name": "Hijacked"},
        ).status_code == 404
        assert client.delete(
            "/api/planned-courses/" + course["id"], headers=auth(student_b)
        ).status_code == 404

        listed = client.get("/api/planned-courses", headers=auth(student_b)).json()
        assert all(c["course_name"] != "Private Course" for c in listed)

    def test_student_cannot_read_another_students_plan(self, client, student_a, student_b):
        plan = client.post("/api/plans", headers=auth(student_a), json={
            "name": "A's plan", "hypothetical_grades": {},
        }).json()
        assert client.get("/api/plans/" + plan["id"], headers=auth(student_b)).status_code == 404


class TestProjectionMath:
    """
    Hand-calculated transcript, cross-checked against the endpoint.

    Student C's verified record:
        Algorithms      4 credits @ 95.0 -> 4.00 points -> 16.00
        Databases       3 credits @ 85.0 -> 3.66 points -> 10.98
        Statistics      3 credits @ 71.0 -> 3.00 points ->  9.00
      completed credits = 10, weighted points = 35.98
      CGPA = 35.98 / 10 = 3.598 -> 3.6

    Planned: two 3-credit courses = 6 remaining credit hours.
    Target 3.8 cumulative:
      required = (3.8 * 16 - 3.6 * 10) / 6 = (60.8 - 36.0) / 6 = 4.133...
      -> above the 4.0 maximum, so NOT achievable.
    """

    @pytest.fixture(scope="class")
    def student_c(self, client, Session):
        sid = make_user(Session, "planning-c@test.com")
        add_mark(Session, sid, "Algorithms", 95.0, 4.0)
        add_mark(Session, sid, "Databases", 85.0, 3.0)
        add_mark(Session, sid, "Statistics", 71.0, 3.0)
        for name in ("Compilers", "Networks"):
            client.post("/api/planned-courses", headers=auth(sid), json={
                "semester": "Spring 2026", "course_name": name, "credit_hours": 3.0,
            })
        return sid

    def test_cgpa_matches_hand_calculation(self, client, student_c):
        res = client.get("/api/dashboard/summary", headers=auth(student_c))
        assert res.status_code == 200, res.text
        assert res.json()["current_cgpa"] == 3.6
        assert res.json()["total_credit_hours"] == 10.0

    def test_unreachable_target_is_reported_as_unreachable(self, client, student_c):
        goal = client.post("/api/goals", headers=auth(student_c), json={
            "target_gpa": 3.8, "target_type": "cumulative",
        }).json()
        scen = client.post("/api/goals/" + goal["id"] + "/projection",
                           headers=auth(student_c)).json()

        assert scen["current_gpa"] == 3.6
        assert scen["completed_credit_hours"] == 10.0
        # Read from planned_courses, NOT the old hardcoded 15.0/semester.
        assert scen["remaining_credit_hours"] == 6.0
        assert scen["has_remaining_courses"] is True

        # 4.13 required against a 4.0 ceiling.
        assert scen["best_case"]["required_avg_grade_points"] == 4.13
        assert scen["best_case"]["achievable"] is False
        assert scen["best_case"]["already_exceeded"] is False

    def test_reachable_target_reports_required_average(self, client, student_c):
        # required = (3.65*16 - 3.6*10) / 6 = (58.4 - 36.0) / 6 = 3.733 -> 3.73
        goal = client.post("/api/goals", headers=auth(student_c), json={
            "target_gpa": 3.65, "target_type": "cumulative",
        }).json()
        scen = client.post("/api/goals/" + goal["id"] + "/projection",
                           headers=auth(student_c)).json()
        assert scen["best_case"]["required_avg_grade_points"] == 3.73
        assert scen["best_case"]["achievable"] is True

    def test_scenarios_are_ordered_best_expected_worst(self, client, student_c):
        goal = client.post("/api/goals", headers=auth(student_c), json={
            "target_gpa": 3.5, "target_type": "cumulative",
        }).json()
        scen = client.post("/api/goals/" + goal["id"] + "/projection",
                           headers=auth(student_c)).json()
        assert (
            scen["best_case"]["projected_gpa"]
            >= scen["expected_case"]["projected_gpa"]
            >= scen["worst_case"]["projected_gpa"]
        )
        # All three come from the same projection function, so they agree on
        # what the target requires.
        required = {s["required_avg_grade_points"] for s in
                    (scen["best_case"], scen["expected_case"], scen["worst_case"])}
        assert len(required) == 1

    def test_no_planned_courses_gives_explicit_no_remaining_state(self, client, Session):
        sid = make_user(Session, "planning-noplan@test.com")
        add_mark(Session, sid, "Solo", 95.0, 3.0)
        goal = client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 3.9, "target_type": "cumulative",
        }).json()
        scen = client.post("/api/goals/" + goal["id"] + "/projection", headers=auth(sid)).json()

        assert scen["remaining_credit_hours"] == 0.0
        assert scen["has_remaining_courses"] is False
        # Explicit "nothing to require" rather than a 0.0 that reads as "you
        # need nothing", and no divide-by-zero.
        assert scen["best_case"]["required_avg_grade_points"] is None
        assert scen["best_case"]["already_exceeded"] is True


class TestCourseImpact:
    def test_impact_ranks_worst_course_first_and_sums_to_the_gap(self, client, Session):
        sid = make_user(Session, "planning-impact@test.com")
        add_mark(Session, sid, "Great", 95.0, 3.0)      # 4.00
        add_mark(Session, sid, "Weak", 64.0, 4.0)       # 2.33
        add_mark(Session, sid, "Withdrawn", 0.0, 3.0, letter="W")

        res = client.get("/api/analysis/course-impact", headers=auth(sid))
        assert res.status_code == 200
        impacts = res.json()

        names = [i["course_name"] for i in impacts]
        assert names[0] == "Weak"
        assert "Withdrawn" not in names  # excluded code carries no impact

        cgpa = client.get("/api/dashboard/summary", headers=auth(sid)).json()["current_cgpa"]
        assert round(sum(i["impact_score"] for i in impacts), 2) == round(4.0 - cgpa, 2)
        assert "costs you" in impacts[0]["rationale"]


# --- Phase 2: planner & simulator -------------------------------------------

class TestPlanner:
    def test_planned_course_crud(self, client, Session):
        sid = make_user(Session, "planning-crud@test.com")
        created = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Compilers", "credit_hours": 3.0,
            "expected_grade_min": "B", "expected_grade_max": "A",
        })
        assert created.status_code == 201, created.text
        course = created.json()
        assert course["expected_grade_min"] == "B"

        patched = client.patch("/api/planned-courses/" + course["id"], headers=auth(sid),
                               json={"credit_hours": 4.0})
        assert patched.status_code == 200
        assert patched.json()["credit_hours"] == 4.0
        # Untouched fields survive a partial patch.
        assert patched.json()["course_name"] == "Compilers"

        assert client.delete("/api/planned-courses/" + course["id"], headers=auth(sid)).status_code == 204
        assert client.get("/api/planned-courses", headers=auth(sid)).json() == []

    def test_excluded_grade_code_rejected_as_expected_grade(self, client, Session):
        sid = make_user(Session, "planning-badgrade@test.com")
        res = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Seminar", "credit_hours": 3.0,
            "expected_grade_min": "W",
        })
        assert res.status_code == 422
        assert "excluded grade code" in res.json()["detail"]

    def test_unknown_expected_grade_rejected(self, client, Session):
        sid = make_user(Session, "planning-unknowngrade@test.com")
        res = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Seminar", "credit_hours": 3.0,
            "expected_grade_max": "Z9",
        })
        assert res.status_code == 422

    def test_load_badge_reflects_history(self, client, Session):
        sid = make_user(Session, "planning-load@test.com")
        # Historical average: 12 credits per semester.
        add_mark(Session, sid, "H1", 90.0, 6.0, semester="Fall 2023")
        add_mark(Session, sid, "H2", 90.0, 6.0, semester="Fall 2023")
        add_mark(Session, sid, "H3", 90.0, 6.0, semester="Spring 2024")
        add_mark(Session, sid, "H4", 90.0, 6.0, semester="Spring 2024")

        for i in range(6):  # 18 credits planned vs 12 baseline -> heavy
            client.post("/api/planned-courses", headers=auth(sid), json={
                "semester": "Fall 2026", "course_name": "C" + str(i), "credit_hours": 3.0,
            })

        load = client.get("/api/planned-courses/load", headers=auth(sid),
                          params={"semester": "Fall 2026"}).json()
        assert load["planned_credit_hours"] == 18.0
        assert load["baseline_credit_hours"] == 12.0
        assert load["baseline_is_estimated"] is False
        assert load["flag"] == "heavy"

    def test_load_baseline_flagged_as_estimate_without_history(self, client, Session):
        sid = make_user(Session, "planning-noload@test.com")
        client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Only", "credit_hours": 3.0,
        })
        load = client.get("/api/planned-courses/load", headers=auth(sid),
                          params={"semester": "Fall 2026"}).json()
        # No completed semester to compare against, and the UI is told so.
        assert load["baseline_is_estimated"] is True
        assert load["flag"] == "light"

    def test_dropped_courses_do_not_count_toward_load(self, client, Session):
        sid = make_user(Session, "planning-dropped@test.com")
        course = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Dropped", "credit_hours": 9.0,
        }).json()
        client.patch("/api/planned-courses/" + course["id"], headers=auth(sid),
                     json={"status": "dropped"})
        load = client.get("/api/planned-courses/load", headers=auth(sid),
                          params={"semester": "Fall 2026"}).json()
        assert load["planned_credit_hours"] == 0.0


class TestSimulator:
    @pytest.fixture
    def seeded(self, client, Session):
        sid = make_user(Session, "planning-sim-" + uuid.uuid4().hex[:8] + "@test.com")
        add_mark(Session, sid, "Base", 95.0, 4.0)  # 4.0 points, 4 credits
        course = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Spring 2026", "course_name": "Future", "credit_hours": 4.0,
        }).json()
        return sid, course["id"]

    def test_simulation_never_writes_to_marks(self, client, Session, seeded):
        """phase.md Phase 2 acceptance: no `marks` row is touched by /simulate."""
        sid, course_id = seeded
        db = Session()
        before = [(m.id, m.score, m.status, m.letter_grade)
                  for m in db.query(Mark).filter(Mark.student_id == sid).all()]
        db.close()

        res = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {course_id: "C"},
        })
        assert res.status_code == 200, res.text

        db = Session()
        after = [(m.id, m.score, m.status, m.letter_grade)
                 for m in db.query(Mark).filter(Mark.student_id == sid).all()]
        db.close()
        assert before == after

    def test_simulated_gpa_matches_hand_calculation(self, client, seeded):
        sid, course_id = seeded
        # 4 credits @ 4.0 + 4 credits @ 2.0 (C) = 24.0 / 8 = 3.0
        res = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {course_id: "C"},
        }).json()
        assert res["current_gpa"] == 4.0
        assert res["projected_gpa"] == 3.0
        assert res["delta_from_current"] == -1.0
        assert res["simulated_credit_hours"] == 4.0

    def test_empty_simulation_is_a_no_op_not_an_error(self, client, seeded):
        sid, _ = seeded
        res = client.post("/api/simulate", headers=auth(sid), json={"hypothetical_grades": {}})
        assert res.status_code == 200
        assert res.json()["delta_from_current"] == 0.0

    def test_another_students_course_id_is_ignored_not_applied(self, client, Session, seeded):
        sid, _ = seeded
        other = make_user(Session, "planning-sim-other-" + uuid.uuid4().hex[:6] + "@test.com")
        their_course = client.post("/api/planned-courses", headers=auth(other), json={
            "semester": "Spring 2026", "course_name": "Theirs", "credit_hours": 4.0,
        }).json()

        res = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {their_course["id"]: "F"},
        }).json()
        assert res["ignored_course_ids"] == [their_course["id"]]
        assert res["projected_gpa"] == res["current_gpa"]

    def test_excluded_grade_cannot_be_simulated(self, client, seeded):
        sid, course_id = seeded
        res = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {course_id: "W"},
        })
        assert res.status_code == 422

    def test_unknown_grade_rejected_rather_than_scored_zero(self, client, seeded):
        sid, course_id = seeded
        res = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {course_id: "Z9"},
        })
        assert res.status_code == 422

    def test_saved_plan_stores_engine_computed_gpa(self, client, seeded):
        sid, course_id = seeded
        plan = client.post("/api/plans", headers=auth(sid), json={
            "name": "Coast", "hypothetical_grades": {course_id: "C"},
        })
        assert plan.status_code == 201, plan.text
        assert plan.json()["projected_gpa"] == 3.0

        fetched = client.get("/api/plans/" + plan.json()["id"], headers=auth(sid)).json()
        assert fetched["scenario"] == {course_id: "C"}

    def test_plans_compare_side_by_side(self, client, seeded):
        sid, course_id = seeded
        client.post("/api/plans", headers=auth(sid), json={
            "name": "Ambitious", "hypothetical_grades": {course_id: "A"},
        })
        client.post("/api/plans", headers=auth(sid), json={
            "name": "Cautious", "hypothetical_grades": {course_id: "C"},
        })
        plans = {p["name"]: p["projected_gpa"]
                 for p in client.get("/api/plans", headers=auth(sid)).json()}
        assert plans["Ambitious"] > plans["Cautious"]


# --- Phase 3: notifications -------------------------------------------------

class TestNotifications:
    def test_reminder_generated_and_not_duplicated_on_refresh(self, client, Session):
        """
        phase.md Phase 3 acceptance: re-running the job for the same semester
        creates no duplicate, enforced by a unique constraint.
        """
        sid = make_user(Session, "planning-notify@test.com")

        first = client.get("/api/notifications", headers=auth(sid)).json()
        types = [n["type"] for n in first]
        assert "add_courses_reminder" in types

        for _ in range(3):
            client.get("/api/notifications", headers=auth(sid))

        db = Session()
        count = db.query(Notification).filter(
            Notification.student_id == sid,
            Notification.type == "add_courses_reminder",
        ).count()
        db.close()
        assert count == 1

    def test_unique_constraint_is_enforced_by_the_database(self, Session):
        """Idempotency must not rest on the application check alone."""
        from sqlalchemy.exc import IntegrityError

        sid = make_user(Session, "planning-uniq@test.com")
        db = Session()
        db.add(Notification(id=str(uuid.uuid4()), student_id=sid,
                            type="enter_grades_reminder", dedupe_key="Fall 2025", payload={}))
        db.commit()
        db.add(Notification(id=str(uuid.uuid4()), student_id=sid,
                            type="enter_grades_reminder", dedupe_key="Fall 2025", payload={}))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.close()

    def test_enter_grades_reminder_when_planned_courses_lack_grades(self, client, Session):
        sid = make_user(Session, "planning-grades-reminder@test.com")
        client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2025", "course_name": "Ungraded", "credit_hours": 3.0,
        })
        notes = client.get("/api/notifications", headers=auth(sid)).json()
        reminder = next(n for n in notes if n["type"] == "enter_grades_reminder")
        assert reminder["payload"]["semester"] == "Fall 2025"
        # Rule 8: the payload must explain why it fired.
        assert reminder["payload"]["planned_course_count"] == 1

    def _milestone_keys(self, Session, sid):
        db = Session()
        rows = db.query(Notification).filter(
            Notification.student_id == sid,
            Notification.type == "milestone_reached",
        ).all()
        db.close()
        return [n.dedupe_key for n in rows]

    def test_only_the_highest_milestone_fires_not_every_one_below_it(self, client, Session):
        """
        A first grade of 4.0 crosses every threshold at once. The student
        should get one congratulation, not six.
        """
        sid = make_user(Session, "planning-milestone@test.com")
        add_mark(Session, sid, "Excellent", 95.0, 3.0)  # CGPA 4.0

        client.get("/api/notifications", headers=auth(sid))
        client.get("/api/notifications", headers=auth(sid))

        keys = self._milestone_keys(Session, sid)
        assert keys == ["4.0"]

    def test_falling_back_does_not_re_congratulate(self, client, Session):
        """
        Dropping from 4.0 to 3.6 must not fire "you've crossed 3.5" — that
        would congratulate the student for going backwards.
        """
        sid = make_user(Session, "planning-milestone-drop@test.com")
        add_mark(Session, sid, "Perfect", 95.0, 4.0)
        client.get("/api/notifications", headers=auth(sid))
        assert self._milestone_keys(Session, sid) == ["4.0"]

        # Drag the CGPA down to ~3.6.
        add_mark(Session, sid, "Weaker", 85.0, 3.0)
        add_mark(Session, sid, "Weakest", 71.0, 3.0)
        client.get("/api/notifications", headers=auth(sid))

        assert self._milestone_keys(Session, sid) == ["4.0"]

    def test_climbing_to_a_new_milestone_does_fire(self, client, Session):
        sid = make_user(Session, "planning-milestone-climb@test.com")
        add_mark(Session, sid, "Okay", 71.0, 3.0)  # 3.0 -> milestone 3.0
        client.get("/api/notifications", headers=auth(sid))
        assert self._milestone_keys(Session, sid) == ["3.0"]

        add_mark(Session, sid, "Great", 95.0, 9.0)  # pulls CGPA to 3.75
        client.get("/api/notifications", headers=auth(sid))

        keys = self._milestone_keys(Session, sid)
        assert "3.7" in keys
        assert len(keys) == len(set(keys))

    def test_at_risk_alert_fires_in_the_same_request_as_the_mark_write(self, client, Session):
        """
        phase.md Phase 3 acceptance: the event-based alert lands in the same
        request cycle as the triggering mark write, not on a later poll.
        """
        sid = make_user(Session, "planning-atrisk@test.com")
        add_mark(Session, sid, "Mediocre", 64.0, 3.0)  # 2.33 points
        client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Spring 2026", "course_name": "Future", "credit_hours": 3.0,
        })
        client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 3.9, "target_type": "cumulative",
        })

        db = Session()
        before = db.query(Notification).filter(
            Notification.student_id == sid,
            Notification.type.in_(("target_at_risk", "falling_behind_target")),
        ).count()
        db.close()
        assert before == 0

        # A mark write, not a notification read, is what triggers the check.
        res = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Another Weak One", "score": 64.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0,
        })
        assert res.status_code == 201, res.text

        db = Session()
        alerts = db.query(Notification).filter(
            Notification.student_id == sid,
            Notification.type.in_(("target_at_risk", "falling_behind_target")),
        ).all()
        db.close()
        assert alerts, "expected an at-risk alert in the same request cycle"
        # Stated plainly, with the numbers that triggered it.
        payload = alerts[0].payload
        assert payload["target_gpa"] == 3.9
        assert "goal_id" in payload

    def test_mark_read_is_scoped_to_owner(self, client, Session):
        sid = make_user(Session, "planning-read-a@test.com")
        other = make_user(Session, "planning-read-b@test.com")
        notes = client.get("/api/notifications", headers=auth(sid)).json()
        assert notes

        assert client.patch(
            "/api/notifications/" + notes[0]["id"] + "/read", headers=auth(other)
        ).status_code == 404

        ok = client.patch("/api/notifications/" + notes[0]["id"] + "/read", headers=auth(sid))
        assert ok.status_code == 200
        assert ok.json()["read_at"] is not None


# --- Phase 4: recommendations & coach ---------------------------------------

class FakeCoachClient:
    """Stand-in for anthropic.Anthropic with a scripted sequence of replies."""

    def __init__(self, replies):
        self._replies = list(replies)
        self.calls = []

        class _Messages:
            def __init__(self, outer):
                self._outer = outer

            def create(self, **kwargs):
                self._outer.calls.append(kwargs)
                text = self._outer._replies.pop(0)

                class _Block:
                    def __init__(self, t):
                        self.text = t

                class _Response:
                    def __init__(self, t):
                        self.content = [_Block(t)]

                return _Response(text)

        self.messages = _Messages(self)


class TestCoachValidationGate:
    def test_reply_using_only_payload_numbers_is_accepted(self):
        recs = [{
            "course_name": "Data Structures", "priority_rank": 1, "credit_hours": 4.0,
            "current_letter_grade": "C+", "current_grade_points": 2.33,
            "points_needed_for_goal": 1.07, "gpa_delta_if_improved": 0.12,
        }]
        client = FakeCoachClient(['{"advice": ["Focus on Data Structures - lifting it could raise your CGPA by 0.12."]}'])
        result = coach.generate_advice(recs, None, client=client)
        assert result["source_validated"] is True
        assert result["advice"]

    def test_fabricated_number_is_rejected_and_fails_closed(self):
        recs = [{
            "course_name": "Data Structures", "priority_rank": 1, "credit_hours": 4.0,
            "current_letter_grade": "C+", "current_grade_points": 2.33,
            "points_needed_for_goal": 1.07, "gpa_delta_if_improved": 0.12,
        }]
        # 0.47 appears nowhere in the payload — and keeps not appearing on retry.
        client = FakeCoachClient([
            '{"advice": ["Focus on Data Structures - it could raise your CGPA by 0.47."]}',
            '{"advice": ["Still wrong: 0.47 improvement."]}',
        ])
        result = coach.generate_advice(recs, None, client=client)
        assert result["source_validated"] is False
        assert result["advice"] == []  # fail closed: no prose at all
        assert "validation_failed" in result["reason"]
        assert len(client.calls) == 2  # one retry, then stop

    def test_correction_retry_can_succeed(self):
        recs = [{
            "course_name": "Data Structures", "priority_rank": 1, "credit_hours": 4.0,
            "current_letter_grade": "C+", "current_grade_points": 2.33,
            "points_needed_for_goal": 1.07, "gpa_delta_if_improved": 0.12,
        }]
        client = FakeCoachClient([
            '{"advice": ["Raise it by 0.47."]}',
            '{"advice": ["Raise Data Structures by 0.12."]}',
        ])
        result = coach.generate_advice(recs, None, client=client)
        assert result["source_validated"] is True
        assert "0.12" in result["advice"][0]
        # The retry told the model what was wrong.
        assert "0.47" in client.calls[1]["messages"][0]["content"]

    def test_malformed_reply_fails_closed(self):
        client = FakeCoachClient(["I'd rather write prose than JSON.", "Still prose."])
        result = coach.generate_advice([], None, client=client)
        assert result["source_validated"] is False
        assert result["advice"] == []

    def test_model_error_fails_closed(self):
        class Exploding:
            class messages:
                @staticmethod
                def create(**kwargs):
                    raise RuntimeError("API down")

        result = coach.generate_advice([], None, client=Exploding())
        assert result["source_validated"] is False
        assert result["advice"] == []

    def test_booleans_do_not_authorise_the_digit_one(self):
        # True must not make "1" a legal number in the reply.
        allowed = coach.collect_numbers({"achievable": True, "gpa": 3.5})
        assert coach.find_unsupported_numbers("You scored 1.7", allowed)

    def test_rounding_is_tolerated(self):
        allowed = coach.collect_numbers({"delta": 0.1234})
        assert coach.find_unsupported_numbers("a 0.12 gain", allowed) == []


class TestCoachEndpoint:
    def test_endpoint_fails_closed_without_an_api_key(self, client, Session, monkeypatch):
        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", None, raising=False)
        sid = make_user(Session, "planning-coach@test.com")
        add_mark(Session, sid, "Weak", 64.0, 4.0)

        res = client.post("/api/coach/advice", headers=auth(sid), json={})
        assert res.status_code == 200
        body = res.json()
        assert body["source_validated"] is False
        assert body["advice"] == []
        # The student still gets the real numbers, just unnarrated.
        assert body["recommendations"]
        assert body["recommendations"][0]["course_name"] == "Weak"

    def test_unachievable_goal_is_stated_plainly_not_encouraged(self, client, Session, monkeypatch):
        """
        phase.md Phase 4 adversarial case: an unachievable goal must not be
        dressed up as false encouragement.
        """
        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", None, raising=False)
        sid = make_user(Session, "planning-coach-hard@test.com")
        add_mark(Session, sid, "Poor", 50.0, 12.0)  # 1.0 points over 12 credits
        client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Spring 2026", "course_name": "Last", "credit_hours": 3.0,
        })
        goal = client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 4.0, "target_type": "cumulative",
        }).json()

        scen = client.post("/api/goals/" + goal["id"] + "/projection", headers=auth(sid)).json()
        assert scen["best_case"]["achievable"] is False

        res = client.post("/api/coach/advice", headers=auth(sid),
                          json={"goal_id": goal["id"]}).json()
        # With no key the coach is silent rather than encouraging — the
        # unachievable state reaches the student through the structured data.
        assert res["source_validated"] is False
        assert res["advice"] == []

    def test_coach_rejects_another_students_goal(self, client, Session):
        a = make_user(Session, "planning-coach-a@test.com")
        b = make_user(Session, "planning-coach-b@test.com")
        goal = client.post("/api/goals", headers=auth(a), json={
            "target_gpa": 3.5, "target_type": "cumulative",
        }).json()
        res = client.post("/api/coach/advice", headers=auth(b), json={"goal_id": goal["id"]})
        assert res.status_code == 404


class TestRecommendations:
    def test_ranked_by_gpa_cost_with_perfect_courses_excluded(self, client, Session):
        sid = make_user(Session, "planning-recs@test.com")
        add_mark(Session, sid, "Perfect", 95.0, 3.0)   # already 4.0
        add_mark(Session, sid, "Bad", 61.0, 4.0)       # 2.0
        add_mark(Session, sid, "Middling", 75.0, 3.0)  # 3.3

        recs = client.get("/api/recommendations", headers=auth(sid)).json()
        names = [r["course_name"] for r in recs]
        assert names == ["Bad", "Middling"]
        assert "Perfect" not in names
        assert recs[0]["priority_rank"] == 1
        assert recs[0]["gpa_delta_if_improved"] > recs[1]["gpa_delta_if_improved"]

    def test_points_needed_is_none_without_a_goal(self, client, Session):
        sid = make_user(Session, "planning-recs-nogoal@test.com")
        add_mark(Session, sid, "Bad", 61.0, 4.0)
        recs = client.get("/api/recommendations", headers=auth(sid)).json()
        # Rule 3: "not applicable" is null, never 0.0.
        assert recs[0]["points_needed_for_goal"] is None


# --- Phase 5: dashboard -----------------------------------------------------

class TestDashboard:
    def test_summary_shape_and_trend(self, client, Session):
        sid = make_user(Session, "planning-dash@test.com")
        add_mark(Session, sid, "S1a", 95.0, 3.0, semester="Fall 2023")
        add_mark(Session, sid, "S2a", 61.0, 3.0, semester="Spring 2024")
        client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Fall 2026", "course_name": "Future", "credit_hours": 3.0,
        })
        client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 3.5, "target_type": "cumulative",
        })

        body = client.get("/api/dashboard/summary", headers=auth(sid)).json()
        assert body["completed_semesters"] == 2
        assert body["target_gpa"] == 3.5
        assert body["scenarios"] is not None
        assert body["goal_progress_percent"] is not None

        trend = body["gpa_trend"]
        assert [p["semester"] for p in trend] == ["Fall 2023", "Spring 2024"]
        assert trend[0]["gpa"] == 4.0
        assert trend[1]["gpa"] == 2.0
        # Cumulative after both = (4.0*3 + 2.0*3) / 6 = 3.0
        assert trend[1]["cumulative_gpa"] == 3.0

    def test_summary_is_fresh_after_a_new_grade(self, client, Session):
        """
        phase.md Phase 5 acceptance: a new verified grade shows up on the next
        load with no manual cache clear.
        """
        sid = make_user(Session, "planning-dash-fresh@test.com")
        add_mark(Session, sid, "First", 95.0, 3.0)

        before = client.get("/api/dashboard/summary", headers=auth(sid)).json()
        assert before["current_cgpa"] == 4.0

        res = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Second", "score": 61.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0,
        })
        assert res.status_code == 201

        after = client.get("/api/dashboard/summary", headers=auth(sid)).json()
        assert after["current_cgpa"] == 3.0
        assert after["total_credit_hours"] == 6.0

    def test_summary_stays_fast_with_sixty_courses(self, client, Session):
        """
        Guards against an N+1 creeping into the summary path. The bound is
        looser than the spec's 300ms p95 so it doesn't flake on a slow CI box;
        a regression of the kind this catches blows past it by an order of
        magnitude.
        """
        sid = make_user(Session, "planning-dash-perf@test.com")
        for i in range(60):
            add_mark(Session, sid, "Course " + str(i), 80.0 + (i % 15),
                     3.0, semester="Sem " + str(i // 6))
        client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 3.5, "target_type": "cumulative",
        })

        client.get("/api/dashboard/summary", headers=auth(sid))  # warm
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            res = client.get("/api/dashboard/summary", headers=auth(sid))
            timings.append(time.perf_counter() - start)
            assert res.status_code == 200

        timings.sort()
        assert timings[len(timings) // 2] < 1.0

    def test_empty_account_returns_zeroes_not_an_error(self, client, Session):
        sid = make_user(Session, "planning-dash-empty@test.com")
        body = client.get("/api/dashboard/summary", headers=auth(sid))
        assert body.status_code == 200
        data = body.json()
        assert data["current_cgpa"] == 0.0
        assert data["gpa_trend"] == []
        assert data["target_gpa"] is None
        assert data["scenarios"] is None
