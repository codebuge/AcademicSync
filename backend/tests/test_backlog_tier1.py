"""
Backlog Tier 1 features:
  #2 Academic standing alerts (probation / honours thresholds)
  #3 Semester comparison view (GET /api/gpa/history)
  #4 Course retake tracker (grade replacement policy)
"""
import uuid

import pytest
from types import SimpleNamespace as NS

from app.core.config import settings
from app.db.models import Mark, Notification
from app.services.calculations import calculate_cgpa, compute_course_impact, resolve_retakes

from tests.test_academic_planning import (  # noqa: F401  (shared fixtures)
    engine, Session, client, add_mark, auth, make_user,
)


def m(mark_id, score, credits=3.0, retake_of=None, letter=None, status="verified"):
    return NS(id=mark_id, course_name="C" + mark_id, semester="S1", score=score,
              credit_hours=credits, status=status, letter_grade=letter,
              retake_of_mark_id=retake_of)


# --- #4 retake policy (pure function) ---------------------------------------

class TestResolveRetakes:
    def test_replace_drops_the_original_even_if_it_was_better(self):
        # "replace" is not "best of" — a worse retake still supersedes.
        # Conflating the two would silently inflate GPAs.
        marks = [m("orig", 95.0), m("new", 61.0, retake_of="orig")]
        kept = [x.id for x in resolve_retakes(marks, [], "replace")]
        assert kept == ["new"]

    def test_best_of_keeps_the_higher_attempt(self):
        marks = [m("orig", 95.0), m("new", 61.0, retake_of="orig")]
        assert [x.id for x in resolve_retakes(marks, [], "best_of")] == ["orig"]

        marks = [m("orig", 61.0), m("new", 95.0, retake_of="orig")]
        assert [x.id for x in resolve_retakes(marks, [], "best_of")] == ["new"]

    def test_best_of_compares_every_attempt_not_just_neighbours(self):
        # The best is first, so comparing pairs would keep both "a" and "c".
        chain = [m("a", 95.0), m("b", 61.0, retake_of="a"), m("c", 70.0, retake_of="b")]
        for marks in (chain, chain[::-1]):
            assert [x.id for x in resolve_retakes(marks, [], "best_of")] == ["a"]
        # Two retakes of the same original.
        fork = [m("a", 50.0), m("b", 95.0, retake_of="a"), m("c", 70.0, retake_of="a")]
        assert [x.id for x in resolve_retakes(fork, [], "best_of")] == ["b"]

    def test_best_of_compares_scores_and_a_tie_keeps_the_newest(self):
        same_grade = [m("a", 97.0), m("b", 95.0, retake_of="a")]
        assert [x.id for x in resolve_retakes(same_grade, [], "best_of")] == ["a"]
        tie = [m("a", 80.0), m("b", 80.0, retake_of="a")]
        assert [x.id for x in resolve_retakes(tie, [], "best_of")] == ["b"]

    def test_an_unconfirmed_retake_replaces_nothing(self):
        marks = [m("a", 50.0), m("b", 95.0, retake_of="a", status="draft")]
        for policy in ("best_of", "replace"):
            assert "a" in [x.id for x in resolve_retakes(marks, [], policy)]
        assert calculate_cgpa(marks, []) == 1.0

    def test_best_of_never_lets_an_excluded_grade_win(self):
        # Withdrawing from a retake must not erase the grade already earned.
        marks = [m("orig", 95.0), m("new", 0.0, retake_of="orig", letter="W")]
        assert [x.id for x in resolve_retakes(marks, [], "best_of")] == ["orig"]

    def test_all_policy_keeps_every_attempt(self):
        marks = [m("orig", 95.0), m("new", 61.0, retake_of="orig")]
        assert len(resolve_retakes(marks, [], "all")) == 2

    def test_unknown_policy_keeps_everything_rather_than_dropping_data(self):
        marks = [m("orig", 95.0), m("new", 61.0, retake_of="orig")]
        assert len(resolve_retakes(marks, [], "nonsense")) == 2

    def test_original_outside_the_list_is_left_alone(self):
        # Semester-GPA calls pass a single semester. A retake sitting in a
        # LATER semester must not retroactively delete this semester's result.
        marks = [m("new", 61.0, retake_of="orig-in-another-semester")]
        assert len(resolve_retakes(marks, [], "replace")) == 1

    def test_does_not_mutate_its_input(self):
        marks = [m("orig", 95.0), m("new", 61.0, retake_of="orig")]
        resolve_retakes(marks, [], "replace")
        assert len(marks) == 2

    def test_chain_of_three_attempts_keeps_only_the_last(self):
        marks = [m("a", 50.0), m("b", 61.0, retake_of="a"), m("c", 95.0, retake_of="b")]
        assert [x.id for x in resolve_retakes(marks, [], "replace")] == ["c"]


class TestRetakeAffectsGpa:
    def test_cgpa_uses_the_replacement_not_the_original(self):
        marks = [m("orig", 50.0, 3.0), m("new", 95.0, 3.0, retake_of="orig")]
        # Counting both would give (1.0*3 + 4.0*3)/6 = 2.5.
        assert calculate_cgpa(marks, [], retake_policy="replace") == 4.0
        assert calculate_cgpa(marks, [], retake_policy="all") == 2.5

    def test_superseded_attempt_is_not_recommended_for_improvement(self, monkeypatch):
        monkeypatch.setattr(settings, "RETAKE_POLICY", "replace", raising=False)
        marks = [m("orig", 50.0, 3.0), m("new", 95.0, 3.0, retake_of="orig")]
        ids = [i["course_id"] for i in compute_course_impact(marks, [])]
        assert "orig" not in ids


# --- #4 retake API ----------------------------------------------------------

class TestRetakeApi:
    def test_create_a_retake_and_see_cgpa_replace(self, client, Session):
        sid = make_user(Session, "retake-" + uuid.uuid4().hex[:6] + "@test.com")
        original = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 50.0, "max_score": 100.0,
            "semester": "Fall 2023", "credit_hours": 3.0}).json()
        assert client.get("/api/cgpa", headers=auth(sid)).json()["cgpa"] == 1.0

        retake = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 95.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0,
            "retake_of_mark_id": original["id"]})
        assert retake.status_code == 201, retake.text
        assert retake.json()["retake_of_mark_id"] == original["id"]

        # The failed attempt no longer drags the CGPA down.
        assert client.get("/api/cgpa", headers=auth(sid)).json()["cgpa"] == 4.0

    def test_a_lower_retake_does_not_reduce_the_cgpa(self, client, Session):
        sid = make_user(Session, "retake-low-" + uuid.uuid4().hex[:6] + "@test.com")
        old = add_mark(Session, sid, "Calculus", 95.0, 3.0, semester="Fall 2023")
        new = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 50.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0, "retake_of_mark_id": old}).json()["id"]

        for path in ("cgpa", "export"):
            assert client.get("/api/" + path, headers=auth(sid)).json()["cgpa"] == 4.0
        assert client.get("/api/dashboard/summary", headers=auth(sid)).json()["current_cgpa"] == 4.0
        replaced = {x["id"]: x["replaced"] for x in client.get("/api/marks", headers=auth(sid)).json()}
        assert replaced == {old: False, new: True}

    def test_a_retaken_course_counts_its_credits_once_everywhere(self, client, Session):
        sid = make_user(Session, "retake-cr-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Physics", 95.0, 3.0, semester="Fall 2023")
        old = add_mark(Session, sid, "Calculus", 50.0, 3.0, semester="Fall 2023")
        retake = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 95.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0, "retake_of_mark_id": old})
        assert retake.status_code == 201, retake.text
        course = client.post("/api/planned-courses", headers=auth(sid), json={
            "semester": "Spring 2025", "course_name": "Networks", "credit_hours": 3.0}).json()
        goal = client.post("/api/goals", headers=auth(sid), json={
            "target_gpa": 3.8, "target_type": "cumulative"}).json()

        def get(path):
            return client.get("/api/" + path, headers=auth(sid)).json()

        assert get("dashboard/summary")["total_credit_hours"] == 6.0
        assert get("gpa/history")["total_credit_hours"] == 6.0
        assert get("export")["total_credit_hours"] == 6.0
        assert get("cgpa")["total_verified_credits"] == 6.0
        # Each semester still shows the credits taken in it.
        assert [s["credit_hours"] for s in get("gpa/history")["semesters"]] == [6.0, 3.0]

        projection = client.post("/api/goals/" + goal["id"] + "/projection", headers=auth(sid)).json()
        assert projection["completed_credit_hours"] == 6.0
        # Straight As once the retake replaces the fail, so more As stay at 4.0.
        assert projection["expected_case"]["projected_gpa"] == 4.0
        # (4.0*6 + 1.0*3) / 9; counting the failed attempt's credits gives 3.25.
        sim = client.post("/api/simulate", headers=auth(sid), json={
            "hypothetical_grades": {course["id"]: "D"}}).json()
        assert sim["projected_gpa"] == 3.0, sim

    def test_cannot_retake_another_students_mark(self, client, Session):
        a = make_user(Session, "retake-a-" + uuid.uuid4().hex[:6] + "@test.com")
        b = make_user(Session, "retake-b-" + uuid.uuid4().hex[:6] + "@test.com")
        theirs = client.post("/api/marks", headers=auth(a), json={
            "course_name": "Private", "score": 95.0, "max_score": 100.0,
            "semester": "Fall 2023", "credit_hours": 3.0}).json()

        res = client.post("/api/marks", headers=auth(b), json={
            "course_name": "Mine", "score": 50.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0,
            "retake_of_mark_id": theirs["id"]})
        assert res.status_code == 404

    def test_cannot_be_a_retake_of_itself(self, client, Session):
        sid = make_user(Session, "retake-self-" + uuid.uuid4().hex[:6] + "@test.com")
        mark = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Solo", "score": 80.0, "max_score": 100.0,
            "semester": "Fall 2023", "credit_hours": 3.0}).json()
        res = client.patch("/api/marks/" + mark["id"], headers=auth(sid),
                           json={"retake_of_mark_id": mark["id"]})
        assert res.status_code == 422

    def test_flagging_a_retake_is_allowed_even_on_an_immutable_mark(self, client, Session):
        """
        SemesterGuard must not block recording a retake relationship — it
        changes no grade and never touches the original attempt — even on a
        mark whose grade is frozen. A grade edit on the same mark is still
        refused, so the carve-out really is limited to that one field.
        """
        sid = make_user(Session, "retake-locked-" + uuid.uuid4().hex[:6] + "@test.com")
        original = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Old", "score": 50.0, "max_score": 100.0,
            "semester": "Fall 2023", "credit_hours": 3.0}).json()
        retake = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Old", "score": 95.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0}).json()

        # Freeze the retake: `locked` is one of the two genuinely immutable
        # states (the other is a transcript-sourced verified mark).
        db = Session()
        db.query(Mark).filter(Mark.id == retake["id"]).update({"status": "locked"})
        db.commit()
        db.close()

        ok = client.patch("/api/marks/" + retake["id"], headers=auth(sid),
                          json={"retake_of_mark_id": original["id"]})
        assert ok.status_code == 200, ok.text
        assert ok.json()["retake_of_mark_id"] == original["id"]

        blocked = client.patch("/api/marks/" + retake["id"], headers=auth(sid),
                               json={"score": 12.0})
        assert blocked.status_code == 403

    def test_owner_can_correct_their_own_self_reported_mark(self, client, Session):
        """
        Marks are created `verified` (self-asserted), so if `verified` alone
        made them immutable a student could never fix a typo in a grade they
        typed themselves.
        """
        sid = make_user(Session, "retake-editable-" + uuid.uuid4().hex[:6] + "@test.com")
        mark = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Typo", "score": 55.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0}).json()
        assert mark["status"] == "verified" and mark["source"] == "manual"

        fixed = client.patch("/api/marks/" + mark["id"], headers=auth(sid),
                             json={"score": 95.0})
        assert fixed.status_code == 200, fixed.text
        assert fixed.json()["score"] == 95.0
        assert client.delete("/api/marks/" + mark["id"], headers=auth(sid)).status_code == 204

    def test_transcript_verified_mark_cannot_be_edited_or_deleted(self, client, Session):
        """The other side of the boundary: institutional data is not the
        student's to rewrite."""
        sid = make_user(Session, "retake-transcript-" + uuid.uuid4().hex[:6] + "@test.com")
        mark = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Official", "score": 80.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0}).json()

        db = Session()
        db.query(Mark).filter(Mark.id == mark["id"]).update({"source": "transcript"})
        db.commit()
        db.close()

        assert client.patch("/api/marks/" + mark["id"], headers=auth(sid),
                            json={"score": 99.0}).status_code == 403
        assert client.delete("/api/marks/" + mark["id"], headers=auth(sid)).status_code == 403


# --- #2 academic standing alerts --------------------------------------------

class TestStandingAlerts:
    def _types(self, Session, sid):
        db = Session()
        rows = db.query(Notification).filter(Notification.student_id == sid).all()
        db.close()
        return [n.type for n in rows]

    def test_probation_warning_fires_below_threshold(self, client, Session):
        sid = make_user(Session, "standing-low-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Failing", 50.0, 6.0)  # 1.0 grade points
        client.get("/api/notifications", headers=auth(sid))

        types = self._types(Session, sid)
        assert "academic_probation_warning" in types
        assert "honors_eligible" not in types

    def test_honors_alert_fires_above_threshold(self, client, Session):
        sid = make_user(Session, "standing-high-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Excellent", 95.0, 6.0)
        client.get("/api/notifications", headers=auth(sid))

        types = self._types(Session, sid)
        assert "honors_eligible" in types
        assert "academic_probation_warning" not in types

    def test_standing_alert_is_not_duplicated_on_refresh(self, client, Session):
        sid = make_user(Session, "standing-dup-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Failing", 50.0, 6.0)
        for _ in range(3):
            client.get("/api/notifications", headers=auth(sid))

        assert self._types(Session, sid).count("academic_probation_warning") == 1

    def test_payload_carries_the_numbers_that_triggered_it(self, client, Session):
        sid = make_user(Session, "standing-why-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Failing", 50.0, 6.0)
        notes = client.get("/api/notifications", headers=auth(sid)).json()
        warning = next(n for n in notes if n["type"] == "academic_probation_warning")
        assert warning["payload"]["cgpa"] == 1.0
        assert warning["payload"]["probation_cgpa"] == settings.PROBATION_CGPA

    def test_no_marks_means_no_probation_warning(self, client, Session):
        # A student who has entered nothing is not on probation.
        sid = make_user(Session, "standing-empty-" + uuid.uuid4().hex[:6] + "@test.com")
        client.get("/api/notifications", headers=auth(sid))
        assert "academic_probation_warning" not in self._types(Session, sid)


# --- #3 semester comparison -------------------------------------------------

class TestSemesterComparison:
    def test_per_semester_gpa_credits_and_distribution(self, client, Session):
        sid = make_user(Session, "compare-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "A1", 95.0, 3.0, semester="Fall 2023", letter="A")
        add_mark(Session, sid, "A2", 95.0, 3.0, semester="Fall 2023", letter="A")
        add_mark(Session, sid, "B1", 61.0, 3.0, semester="Spring 2024", letter="C")

        body = client.get("/api/gpa/history", headers=auth(sid))
        assert body.status_code == 200, body.text
        data = body.json()

        assert [s["semester"] for s in data["semesters"]] == ["Fall 2023", "Spring 2024"]
        assert data["semesters"][0]["gpa"] == 4.0
        assert data["semesters"][0]["credit_hours"] == 6.0
        assert data["semesters"][0]["course_count"] == 2
        assert data["semesters"][0]["grade_distribution"] == {"A": 2}

        assert data["semesters"][1]["gpa"] == 2.0
        # Cumulative after both = (4.0*6 + 2.0*3) / 9 = 3.33
        assert data["semesters"][1]["cumulative_gpa"] == 3.33

        assert data["overall_cgpa"] == 3.33
        assert data["total_credit_hours"] == 9.0
        assert data["grade_distribution"] == {"A": 2, "C": 1}

    def test_excluded_grades_are_counted_but_not_credited(self, client, Session):
        sid = make_user(Session, "compare-w-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, sid, "Kept", 95.0, 3.0, semester="Fall 2023", letter="A")
        add_mark(Session, sid, "Dropped", 0.0, 3.0, semester="Fall 2023", letter="W")

        sem = client.get("/api/gpa/history", headers=auth(sid)).json()["semesters"][0]
        assert sem["gpa"] == 4.0             # W contributes no grade points
        assert sem["credit_hours"] == 3.0    # ...and no credit hours
        assert sem["course_count"] == 2      # ...but it stays visible
        assert sem["grade_distribution"] == {"A": 1, "W": 1}

    def test_empty_account_returns_zeroes(self, client, Session):
        sid = make_user(Session, "compare-empty-" + uuid.uuid4().hex[:6] + "@test.com")
        data = client.get("/api/gpa/history", headers=auth(sid)).json()
        assert data["semesters"] == []
        assert data["overall_cgpa"] == 0.0
        assert data["grade_distribution"] == {}

    def test_scoped_to_the_requesting_student(self, client, Session):
        a = make_user(Session, "compare-a-" + uuid.uuid4().hex[:6] + "@test.com")
        b = make_user(Session, "compare-b-" + uuid.uuid4().hex[:6] + "@test.com")
        add_mark(Session, a, "Only Mine", 95.0, 3.0, semester="Fall 2023")

        assert client.get("/api/gpa/history", headers=auth(b)).json()["semesters"] == []
