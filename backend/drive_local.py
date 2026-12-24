"""Drive the running local app the way the frontend does: real Supabase-signed JWT."""
import json
import os
import sys

import httpx
from jose import jwt

BASE = "http://127.0.0.1:8000"
SECRET = os.environ["SUPABASE_JWT_SECRET"]
TOK = jwt.encode({"sub": "demo-student", "email": "demo@academicsync.dev"}, SECRET, algorithm="HS256")
c = httpx.Client(base_url=BASE, headers={"Authorization": "Bearer " + TOK}, timeout=20)


def show(label, r, *extra):
    flag = "OK " if r.status_code < 400 else "ERR"
    print(flag + " " + label.ljust(34) + str(r.status_code) + ("  " + " ".join(extra) if extra else ""))
    if r.status_code >= 400:
        print("      " + r.text[:200])
    return r


print("— marks —")
for name, score, cr, sem in [
    ("DS101 - Data Structures", 88.0, 3.0, "Fall 2024"),
    ("Algorithms", 92.0, 3.0, "Fall 2024"),
    ("Calculus", 61.0, 4.0, "Fall 2024"),
    ("Thermodynamics", 55.0, 3.0, "Spring 2025"),
]:
    show("POST /marks " + name[:18], c.post("/api/marks", json={
        "course_name": name, "score": score, "max_score": 100.0,
        "semester": sem, "credit_hours": cr}))

print("      cgpa =", c.get("/api/cgpa").json())

print("\n— planner —")
pc = show("POST /planned-courses", c.post("/api/planned-courses", json={
    "semester": "Fall 2025", "course_name": "Compilers", "credit_hours": 3.0,
    "expected_grade_min": "B", "expected_grade_max": "A"})).json()
show("GET  /planned-courses/load", c.get("/api/planned-courses/load",
                                         params={"semester": "Fall 2025"}))
print("      load =", c.get("/api/planned-courses/load", params={"semester": "Fall 2025"}).json())

print("\n— goal + projection —")
goal = show("POST /goals", c.post("/api/goals", json={
    "target_gpa": 3.5, "target_type": "cumulative"})).json()
proj = show("POST /goals/{id}/projection", c.post("/api/goals/" + goal["id"] + "/projection")).json()
print("      current=%s remaining=%scr  best=%s expected=%s worst=%s" % (
    proj["current_gpa"], proj["remaining_credit_hours"],
    proj["best_case"]["projected_gpa"], proj["expected_case"]["projected_gpa"],
    proj["worst_case"]["projected_gpa"]))

print("\n— analysis —")
imp = show("GET  /analysis/course-impact", c.get("/api/analysis/course-impact")).json()
print("      worst:", imp[0]["rationale"])
show("GET  /recommendations", c.get("/api/recommendations"))
hist = show("GET  /gpa/history", c.get("/api/gpa/history")).json()
print("      semesters:", [(s["semester"], s["gpa"]) for s in hist["semesters"]],
      "dist:", hist["grade_distribution"])

print("\n— simulator —")
sim = show("POST /simulate", c.post("/api/simulate", json={
    "hypothetical_grades": {pc["id"]: "A"}})).json()
print("      %s -> %s (%+.2f)" % (sim["current_gpa"], sim["projected_gpa"], sim["delta_from_current"]))

print("\n— retake —")
marks = c.get("/api/marks").json()
weak = next(m for m in marks if m["course_name"] == "Thermodynamics")
before = c.get("/api/cgpa").json()["cgpa"]
rt = show("POST /marks (retake)", c.post("/api/marks", json={
    "course_name": "Thermodynamics", "score": 95.0, "max_score": 100.0,
    "semester": "Fall 2025", "credit_hours": 3.0,
    "retake_of_mark_id": weak["id"]}))
after = c.get("/api/cgpa").json()["cgpa"]
print("      cgpa %s -> %s (failed attempt replaced)" % (before, after))

print("\n— notifications —")
notes = show("GET  /notifications", c.get("/api/notifications")).json()
for n in notes:
    print("      [%s] %s" % (n["type"], str(n["payload"].get("message", ""))[:70]))

print("\n— dashboard —")
d = show("GET  /dashboard/summary", c.get("/api/dashboard/summary")).json()
print("      " + json.dumps({k: d[k] for k in (
    "current_cgpa", "total_credit_hours", "target_gpa",
    "projected_graduation_gpa", "goal_progress_percent", "unread_notifications")}))

print("\n— export —")
j = show("GET  /export?format=json", c.get("/api/export", params={"format": "json"})).json()
print("      %d courses, cgpa %s" % (j["course_count"], j["cgpa"]))
csv_res = show("GET  /export?format=csv", c.get("/api/export", params={"format": "csv"}))
print("      " + csv_res.text.strip().splitlines()[0])
print("      " + csv_res.text.strip().splitlines()[-1])

print("\n— coach (no ANTHROPIC_API_KEY -> fails closed) —")
adv = show("POST /coach/advice", c.post("/api/coach/advice", json={"goal_id": goal["id"]})).json()
print("      validated=%s advice=%s recs=%d" % (
    adv["source_validated"], adv["advice"], len(adv["recommendations"])))
print("      reason:", adv["reason"])
