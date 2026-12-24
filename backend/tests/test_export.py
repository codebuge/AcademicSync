"""Export of the student's academic record (backlog Tier 2 #6 + Tier 5 #14)."""
import csv
import io
import uuid

from app.db.models import Mark

from tests.test_academic_planning import (  # noqa: F401  (shared fixtures)
    engine, Session, client, add_mark, auth, make_user,
)


def new_student(Session, label):
    return make_user(Session, label + "-" + uuid.uuid4().hex[:6] + "@test.com")


class TestExport:
    def test_json_export_contains_only_confirmed_grades(self, client, Session):
        sid = new_student(Session, "export-json")
        add_mark(Session, sid, "Counted", 95.0, 3.0, semester="Fall 2024", letter="A")
        add_mark(Session, sid, "Still Drafting", 100.0, 3.0, semester="Fall 2024",
                 letter="A", status="draft")

        res = client.get("/api/export", headers=auth(sid), params={"format": "json"})
        assert res.status_code == 200, res.text
        body = res.json()

        names = [c["course_name"] for c in body["courses"]]
        assert names == ["Counted"]
        assert body["cgpa"] == 4.0
        assert body["total_credit_hours"] == 3.0
        assert body["course_count"] == 1
        assert "attachment" in res.headers["content-disposition"]

    def test_excluded_grades_are_listed_but_flagged_as_not_counting(self, client, Session):
        sid = new_student(Session, "export-excluded")
        add_mark(Session, sid, "Real", 95.0, 3.0, semester="Fall 2024", letter="A")
        add_mark(Session, sid, "Withdrew", 0.0, 3.0, semester="Fall 2024", letter="W")

        body = client.get("/api/export", headers=auth(sid), params={"format": "json"}).json()
        by_name = {c["course_name"]: c for c in body["courses"]}

        assert by_name["Real"]["counts_toward_gpa"] is True
        assert by_name["Withdrew"]["counts_toward_gpa"] is False
        # Visible on the record, but contributing no credit hours.
        assert body["total_credit_hours"] == 3.0

    def test_superseded_retake_attempt_is_not_exported(self, client, Session):
        sid = new_student(Session, "export-retake")
        original = client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 50.0, "max_score": 100.0,
            "semester": "Fall 2023", "credit_hours": 3.0}).json()
        client.post("/api/marks", headers=auth(sid), json={
            "course_name": "Calculus", "score": 95.0, "max_score": 100.0,
            "semester": "Fall 2024", "credit_hours": 3.0,
            "retake_of_mark_id": original["id"]})

        body = client.get("/api/export", headers=auth(sid), params={"format": "json"}).json()
        semesters = [c["semester"] for c in body["courses"]]
        assert semesters == ["Fall 2024"]
        # The exported CGPA matches what the app shows.
        assert body["cgpa"] == client.get("/api/cgpa", headers=auth(sid)).json()["cgpa"]

    def test_csv_export_parses_and_matches_json(self, client, Session):
        sid = new_student(Session, "export-csv")
        add_mark(Session, sid, "Algorithms", 95.0, 4.0, semester="Fall 2024", letter="A")
        add_mark(Session, sid, "Databases", 71.0, 3.0, semester="Fall 2024", letter="B")

        res = client.get("/api/export", headers=auth(sid), params={"format": "csv"})
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/csv")

        data_lines = [l for l in res.text.splitlines() if l and not l.startswith("#")]
        rows = list(csv.DictReader(io.StringIO("\n".join(data_lines))))
        assert {r["course_name"] for r in rows} == {"Algorithms", "Databases"}
        assert rows[0]["semester"] == "Fall 2024"

        body = client.get("/api/export", headers=auth(sid), params={"format": "json"}).json()
        assert len(rows) == body["course_count"]
        assert "# CGPA," + str(body["cgpa"]) in res.text

    def test_csv_quotes_course_names_containing_commas(self, client, Session):
        sid = new_student(Session, "export-comma")
        add_mark(Session, sid, 'Ethics, Law "and" Society', 95.0, 3.0,
                 semester="Fall 2024", letter="A")

        res = client.get("/api/export", headers=auth(sid), params={"format": "csv"})
        data_lines = [l for l in res.text.splitlines() if l and not l.startswith("#")]
        rows = list(csv.DictReader(io.StringIO("\n".join(data_lines))))

        # Round-trips intact rather than splitting into extra columns.
        assert len(rows) == 1
        assert rows[0]["course_name"] == 'Ethics, Law "and" Society'

    def test_empty_record_exports_cleanly_in_both_formats(self, client, Session):
        sid = new_student(Session, "export-empty")

        body = client.get("/api/export", headers=auth(sid), params={"format": "json"}).json()
        assert body["courses"] == []
        assert body["cgpa"] == 0.0

        res = client.get("/api/export", headers=auth(sid), params={"format": "csv"})
        assert res.status_code == 200
        assert "course_name" in res.text  # header row still present

    def test_export_is_scoped_to_the_requesting_student(self, client, Session):
        a = new_student(Session, "export-a")
        b = new_student(Session, "export-b")
        add_mark(Session, a, "Only Mine", 95.0, 3.0, semester="Fall 2024", letter="A")

        body = client.get("/api/export", headers=auth(b), params={"format": "json"}).json()
        assert body["courses"] == []
        assert body["student_id"] == b

    def test_unknown_format_rejected(self, client, Session):
        sid = new_student(Session, "export-bad")
        assert client.get("/api/export", headers=auth(sid),
                          params={"format": "pdf"}).status_code == 422

    def test_export_requires_auth(self, client):
        assert client.get("/api/export").status_code == 401
