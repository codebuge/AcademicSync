# 🎓 AcademicSync — CGPA & GPA Academic Tracker

AcademicSync is a modern, responsive full-stack university academic tracker featuring OCR-powered grading scale extraction at signup, semester-aware guard logic, transcript reconciliation, and future CGPA projections.

Converted from a Flutter + SQLite mobile app to a **Next.js 14 App Router + FastAPI + Supabase** web application.

---

## 📁 Project Structure

```
d:/summer/
├── backend/              # FastAPI REST API (Python)
│   ├── app/
│   │   ├── api/          # API route handlers (endpoints.py)
│   │   ├── core/         # Settings and configurations (config.py)
│   │   ├── db/           # Database connections and SQLAlchemy models
│   │   ├── models/       # Pydantic validation schemas (schemas.py)
│   │   └── services/     # Business logic modules
│   │       ├── auth.py          # Supabase JWT decoding and role checking
│   │       ├── calculations.py  # GPA, CGPA & Future GPA Projection formulas
│   │       ├── ocr.py           # Google Vision document parsing & custom scale OCR
│   │       ├── pdf_parser.py    # PDF transcript parser & reconciliation logic
│   │       └── semester_guard.py# Block rules for transcripts (Semester 1 lock)
│   └── tests/            # Pytest suite (conftest, integration, calculations)
│
├── frontend/             # Next.js 14 App Router Web App (TypeScript)
│   ├── app/              # Routes (Dashboard, Marks, Transcript, Analysis, Auth)
│   ├── components/       # Custom React components (charts, uploads, tables)
│   │   └── ui/           # Radix-based shadcn UI primitives
│   ├── lib/              # Supabase browser client, API wrappers, utility helpers
│   ├── store/            # Unified Zustand state management
│   └── types/            # TypeScript schemas matching backend models
│
└── supabase/             # Supabase Config & Database migrations
    └── migrations/
        ├── 001_initial_schema.sql  # User, marks, transcript tables
        └── 002_FIXES.SQL           # Per-user grading scale, STABLE isolation, GPA triggers
```

---

## 🧠 Technology Stack

| Layer | Technology | Description |
|---|---|---|
| **Frontend** | Next.js 14 (App Router), TypeScript, Tailwind CSS, Zustand, Recharts | Premium dark mode web portal with glassmorphic cards, custom scrollbars, and micro-animations. |
| **Backend** | FastAPI, Python 3.10+, SQLAlchemy | REST API layer handling OCR image extraction, PDF ingestion, and projections. |
| **Database** | Supabase (PostgreSQL) | Primary data layer using Row Level Security (RLS) policies, PL/pgSQL database calculation triggers, and Auth. |
| **OCR / Ingestion** | Google Vision API, pdfplumber | Parses grades/credits from transcripts and parses grading scale tables at signup. |

---

## ⚙️ Backend Setup & Run

### 1. Install Dependencies
Make sure you run using a system Python installation:
```bash
cd backend
C:\python\python.exe -m pip install -r requirements.txt
```

### 2. Configure Environment
Create a `.env` file inside `backend/` from `.env.example`:
```ini
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-supabase-service-role-key
SUPABASE_JWT_SECRET=local-runs-only-ignored-when-SUPABASE_URL-is-set
DATABASE_URL=postgresql://postgres:password@db.your-project.supabase.co:5432/postgres
GOOGLE_VISION_API_KEY=your-google-cloud-vision-api-key
REDIS_URL=redis://localhost:6379
ALLOWED_ORIGINS=http://localhost:3000
```

### 3. Run FastAPI Dev Server
```bash
$env:PYTHONPATH = "."
uvicorn app.main:app --reload
```
Interactive docs will load at [http://localhost:8000/docs](http://localhost:8000/docs).

### 4. Running Backend Tests
Ensure your python command uses the correct system path:
```bash
C:\python\python.exe -m pytest
```

---

## 🌐 Frontend Setup & Run

### 1. Install Dependencies
```bash
cd frontend
npm install
```

### 2. Configure Environment
Create a `.env.local` file inside `frontend/`:
```ini
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-anon-key
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 3. Run Dev Server
```bash
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) to view the application.

### 4. Build Production Bundle
```bash
npm run build
```

---

## 🗄️ Database & Grading Scale Logic

### 1. Per-User Grading Scale
During signup, users upload a screenshot of their university's grading scale.
- If OCR parses it successfully, rows are mapped to `public.grading_scale_rows` linked to the user's UUID.
- **Failures are handled explicitly**:
  - `GRADING_SCALE_LOW_CONFIDENCE`: Displays an amber caution retry screen with image capture tips and a reference photo.
  - `GRADING_SCALE_MALFORMED`: Displays a red warning screen outlining table criteria (Range → Letter → Points).

Students can correct the scale later under **Settings → Grading Scale**
(`GET`/`PUT /api/grading-scale`). Each grade needs only its lowest percent; it
runs up to the next grade, so no score falls between two rows. Saving updates
existing marks: self-entered marks keep their score and get a new letter,
transcript marks keep their letter and get a new score.

### 2. Semester Guard Ingestion Rules
- **Semester 1**: PDF transcript uploads are locked. Only manual/OCR mark creation is enabled.
- **Semester 2+**: Transcript PDF uploads unlock, triggering a cross-check verification. Existing draft marks matching course names are automatically promoted to `verified` and updated with authoritative transcript values.

### 3. Course Marks
On **Course Marks**, students save each quiz, assignment and exam of a planned
course with its weight, and see the grade so far and what the rest must bring.
These are stored in `planned_courses.parts` and never affect the GPA. When
everything is graded, **Add to my marks** turns the course into a real mark.
Ungraded work with a date shows on the dashboard and gives a reminder from 3 days
before and again from the day before, in the app and by email if those are on.

### 4. Moving to the Next Semester
The Marks and Planner pages show a **Move to Semester N** button once the current
semester is complete: at least one graded course, and no planned or unconfirmed
course still waiting for a grade. `GET /api/users/me/semester` says what is
missing; `PATCH` without a body moves on, or returns 409 with the reason.

### 5. Email Reminders
Students turn these on in Settings. To send them, set `SMTP_HOST`, `SMTP_PORT`
(587, STARTTLS), `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` and `APP_URL`, then run this
once a day from a scheduler:
```bash
python -m app.send_reminders
```
On Railway, add a second service from the same `backend/` folder with that start
command, a cron schedule such as `0 8 * * *`, and the same variables as the API.
Without `SMTP_HOST` the switch in Settings refuses to turn on.

---

## 🎯 AI Academic Planning & GPA Prediction

An advisory layer over the tracking core: it reads verified marks and turns them
into goals, projections, plans and coaching. It writes to `marks` only when a
student enters the grade for a finished planned course, and
never transitions a mark's status — `SemesterGuard` remains the sole authority
over the mark lifecycle.

### Modules (`backend/app/services/`)

| File | Responsibility |
|---|---|
| `calculations.py` | Extended with `compute_course_impact()`, `letter_to_grade_points()` and the canonical `GRADE_TO_POINTS` map. Single source of truth for every number surfaced. |
| `goal_advisor.py` | Goal persistence + best/expected/worst scenarios, all three from one call each to `get_cgpa_projection()`. |
| `semester_planner.py` | `planned_courses` CRUD and the heavy/balanced/light course-load heuristic. |
| `simulator.py` | Stateless what-if projection and explicitly saved plans. |
| `notification_engine.py` | Lifecycle reminders, milestones and goal-risk alerts. |
| `recommendation_engine.py` | Priority-ranked structured recommendations — numbers only, no prose. |
| `coach.py` | Claude narration behind a numeric-validation gate. |
| `cache.py` | Redis projection/impact cache; a pure performance layer. |

### API surface

```
GET    /api/analysis/course-impact       Courses ranked by GPA cost
POST   /api/goals                        Set a target GPA
GET    /api/goals  ·  GET/DELETE /api/goals/{id}
POST   /api/goals/{id}/projection        best / expected / worst scenarios
GET    /api/planned-courses  ·  POST/PATCH/DELETE   PATCH `parts` saves course marks
POST   /api/planned-courses/{id}/complete     Enter the grade; it becomes a mark
GET    /api/planned-courses/load?semester=…   heavy | balanced | light
POST   /api/simulate                     What-if; writes nothing
POST   /api/plans  ·  GET /api/plans  ·  GET/DELETE /api/plans/{id}
GET    /api/notifications  ·  PATCH /api/notifications/{id}/read
GET    /api/recommendations
POST   /api/coach/advice                 Narrated advice, or fails closed
GET    /api/dashboard/summary            Everything the dashboard renders
```

### Frontend routes

`/goals` (target + scenario cards + coach) · `/planner` (planned courses +
load badge) · `/simulator` (what-if + saved-plan comparison) · `/courses`
(quiz and exam marks per course; `/try` has a public final exam calculator). The dashboard
gains a goal-progress card, GPA trend line, notification feed and focus list.

### Configuration

`ANTHROPIC_API_KEY` — optional. Without it the coach **fails closed**: the API
returns `source_validated: false` with an empty `advice` list, and the UI shows
the engine's structured numbers instead of prose. No unvalidated number is ever
displayed.

### Implementation notes — where this departs from the design docs

The specs in `design.md` / `architecture.md` were written against a schema and
infrastructure this repository does not have. Three deliberate deviations:

1. **No `semesters` / `students` tables.** The design DDL assumes
   `semester_id uuid references semesters(id)` and `students(id)`. This codebase
   stores the semester as free text on `marks` and the student in `users`. The
   new tables follow the real shape: `student_id → users.id`, `semester TEXT`.

2. **Ownership is enforced at the API layer, not by Postgres RLS.** The backend
   connects with a privileged connection, so RLS would not be the effective
   boundary; every query filters on `student_id == current_user.id`, exactly as
   `marks` already does, and another student's row returns 404. Cross-student
   isolation is covered by API-level tests with two seeded accounts.

3. **Notifications are computed on read, not by `pg_cron` or APScheduler.**
   Both scheduler options in `architecture.md` §4 need infrastructure that
   isn't here (no SQL migrations — the schema is built by
   `Base.metadata.create_all` — no `job_queue`, and a single uvicorn process
   with no worker). Checks run when the feed is read and on the mark-write
   event path. This cannot miss a firing, needs nothing restored after a
   redeploy, and stays idempotent via a `UNIQUE(student_id, type, dedupe_key)`
   constraint. Students who turn on email reminders also get these checks from
   the scheduled `app/send_reminders.py`.

### Backlog Tier 1 additions

| Feature | Where |
|---|---|
| **#1 What-if simulator** | `simulator.py`, `POST /api/simulate`, `/simulator` page. Path is `/api/simulate` (per `trd.md` §5), not `/api/gpa/simulate`. |
| **#2 Academic standing alerts** | `notification_engine._check_academic_standing`, fired on the same mark-write path as every other check. Types `academic_probation_warning` / `honors_eligible`. |
| **#3 Semester comparison** | `GET /api/gpa/history` → per-semester GPA, running CGPA, credit hours, grade distribution. Rendered by `SemesterComparison` on `/analysis` (line chart + stacked distribution bar + table). |
| **#4 Course retake tracker** | `Mark.retake_of_mark_id`, `calculations.resolve_retakes()`, retake column on the marks table. |
| **#8 Goal-setting + milestones** | `goal_advisor.py`, `academic_goals`, `/goals` page. Table is `academic_goals` (per `design.md`), not `gpa_goals`. |

**Retake policy** (`RETAKE_POLICY`, default `best_of`):

- `best_of` — every linked attempt at the course is compared and the highest score counts. An excluded code (`I`/`P`/`NP`/`W`) never wins, so withdrawing from a retake can't erase a grade you already earned.
- `replace` — the newer attempt supersedes the original, even if it scored lower.
- `all` — every attempt counts.

Only confirmed marks take part, so an unconfirmed retake changes nothing yet.

Resolution happens inside `calculate_gpa()`, so every GPA/CGPA path inherits it.
It only supersedes attempts present in the list it is given: a semester-GPA call
passes one semester, so a retake in a *later* semester doesn't retroactively
erase that semester's own result — it only moves CGPA, where both attempts are
in scope. Flagging a retake is allowed on a verified/locked mark (it changes no
grade and never touches the original); every other field stays locked.

**Standing thresholds** (`PROBATION_CGPA` 2.0, `HONORS_CGPA` 3.5): settings, not
a `standing_thresholds` table. There is no institution dimension in this schema
yet, so a table would hold a single unvarying row. `_check_academic_standing()`
already takes the thresholds as parameters, so backlog Tier 2 #7
(multi-university scales) can supply them per institution without changing the
logic.

### Mark mutability

Marks are created `verified`: AcademicSync is a self-report tracker, so a
manually entered mark is the student asserting their own grade and it counts
immediately. Defaulting to `draft` would leave every Semester 1 student on a
permanent 0.00 GPA, since `SemesterGuard` bars them from uploading the
transcript that is the only path to verification.

Because `verified` on a self-entered mark means "the student says so" rather
than "an institution confirmed it", the immutability boundary is the *source*
of the data, not the flag (`_immutability_reason` in `endpoints.py`):

| Mark | Editable / deletable by its owner |
|---|---|
| `draft` / `pending_verification` | yes |
| `verified`, `source = manual` or `ocr_extracted` | yes — it's their own claim, and typos must be fixable |
| `verified`, `source = transcript` | **no** — editing would falsify the institutional record |
| `locked` | **no** — `SemesterGuard` has closed the semester out |

Update and delete both route through that one function. Previously update
refused every `verified` mark while delete allowed it, which — given marks are
created verified — meant a student could not correct a typo but *could* delete
the mark and re-add it. Flagging a retake (`retake_of_mark_id`) stays allowed
even on an immutable mark: it changes no grade and never touches the original
attempt.

### Running the test suites

```bash
cd backend
pytest tests/ --ignore=tests/test_e2e_full_journey.py
```

`test_e2e_full_journey.py` is a true end-to-end suite: it drives a **running
server** over HTTP rather than an in-process app. Start one against a scratch
database first, then point the suite at it:

```bash
DATABASE_URL="sqlite:///./e2e.db" SECRET_KEY=dev SUPABASE_JWT_SECRET=dev uvicorn app.main:app --port 8095
```

```bash
API_BASE_URL=http://127.0.0.1:8095 TEST_DATABASE_URL="sqlite:///./e2e.db" SECRET_KEY=dev SUPABASE_JWT_SECRET=dev pytest tests/test_e2e_full_journey.py
```

Both processes must share the same `DATABASE_URL`/`TEST_DATABASE_URL` — several
phases set up fixtures by writing to the database directly. Start from a fresh
database and a freshly started server each run: the suite's phases build on one
another's state, and the OCR rate-limit test assumes the server's in-memory
quota counters start empty.

### Export

`GET /api/export?format=csv|json` — the student's academic record. Verified and
locked marks only (drafts are working notes), with retake-superseded attempts
dropped so the exported CGPA matches what the app shows. Download buttons sit
above the course table on `/marks`. Covers backlog #6 and #14. **PDF report**
next to them opens `/report`, a print-ready page the browser saves as a PDF, so
names in any script work without bundling fonts.
