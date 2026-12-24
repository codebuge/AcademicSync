import pytest
import pytest_asyncio
import os
import base64
import httpx
from dataclasses import dataclass, field
from PIL import Image, ImageDraw
from fpdf import FPDF

# Configure DATABASE_URL for tests.
#
# A file-backed SQLite, not ":memory:". An in-memory SQLite database is scoped
# to a single connection/thread, so tests that drive the app through an ASGI
# transport hit a connection with no tables ("no such table: users"). A temp
# file is shared across threads and is deleted at session start so each run
# begins clean.
import tempfile

_DEFAULT_TEST_DB = os.path.join(tempfile.gettempdir(), "academicsync_test.db")
if os.path.exists(_DEFAULT_TEST_DB):
    try:
        os.remove(_DEFAULT_TEST_DB)
    except OSError:
        pass

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL", "sqlite:///" + _DEFAULT_TEST_DB.replace("\\", "/")
)
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only"
os.environ["SUPABASE_JWT_SECRET"] = "test-secret-key-for-pytest-only"

from app.main import app
from app.db.session import Base, engine

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
if not API_BASE_URL.startswith("http://") and not API_BASE_URL.startswith("https://"):
    API_BASE_URL = f"http://{API_BASE_URL}"

@dataclass
class TestContext:
    student_token: str = ""
    student_id: str = ""
    student_email: str = ""
    student_password: str = ""
    student_b_token: str = ""
    student_b_id: str = ""
    student_b_email: str = ""
    student_b_password: str = ""
    mark_ids: list = field(default_factory=list)
    transcript_id: str = ""

@pytest.fixture(scope="session")
def ctx() -> TestContext:
    """Shared state across all test phases"""
    return TestContext()

@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def client():
    """
    Shared async client for the full-journey E2E suite, which runs against a
    live server at API_BASE_URL.

    Session-scoped on a session-scoped loop: the suite's tests share this
    client and the mutable `ctx`, so they must all run on the same event
    loop. (The old hand-rolled `event_loop` fixture is gone — pytest-asyncio
    manages loop scope itself now, via the settings in pytest.ini.)
    """
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=30.0) as c:
        yield c

@pytest.fixture(scope="session", autouse=True)
def generate_fixtures():
    """Create sample_grades.png, blurry_grades.png, sample_transcript.pdf before tests run"""
    fixtures_dir = os.path.join(os.path.dirname(__file__), "fixtures")
    os.makedirs(fixtures_dir, exist_ok=True)
    
    # 1. Clear grades table PNG
    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((10, 10), "Course Name | Credits | Score | Grade", fill=(0, 0, 0))
    d.text((10, 40), "Introduction to CS | 3.0 | 95.0 | A", fill=(0, 0, 0))
    d.text((10, 70), "Calculus I | 4.0 | 88.0 | B", fill=(0, 0, 0))
    d.text((10, 100), "English Composition II | 3.0 | 91.0 | A-", fill=(0, 0, 0))
    img.save(os.path.join(fixtures_dir, "sample_grades.png"))
    
    # 2. Blurry grades table PNG with low_confidence marker
    img_blurry = Image.new("RGB", (400, 200), color=(255, 255, 255))
    d_blurry = ImageDraw.Draw(img_blurry)
    d_blurry.text((10, 10), "Course Name | Credits | Score | Grade", fill=(0, 0, 0))
    d_blurry.text((10, 40), "Chemistry I | 4.0 | 75.0 | C", fill=(0, 0, 0))
    d_blurry.text((10, 70), "Physics I | 4.0 | 82.0 | B", fill=(0, 0, 0))
    img_path = os.path.join(fixtures_dir, "blurry_grades.png")
    img_blurry.save(img_path)
    
    # Append low_confidence bytes to blurry_grades.png
    with open(img_path, "ab") as f:
        f.write(b"\nlow_confidence\n")
        
    # 3. Create sample_transcript.pdf
    pdf_path = os.path.join(fixtures_dir, "sample_transcript.pdf")
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(200, 10, text="Semester 1", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.cell(200, 10, text="DS101 Data Structures 3.0 B+", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(200, 10, text="AL101 Algorithms 3.0 A", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(200, 10, text="OS101 Operating Systems 3.0 C", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(200, 10, text="CA101 Calculus 2.0 D", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(200, 10, text="EN101 English 1.0 A+", new_x="LMARGIN", new_y="NEXT")
    pdf.output(pdf_path)
    return

@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Create all tables once per test session."""
    Base.metadata.create_all(bind=engine)


@pytest.fixture
def db_session():
    """
    A short-lived SQLAlchemy session against a fresh schema.

    Function-scoped and torn down after each test so a test that leaves a
    half-written row can't leak it into the next one.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.session import Base as _Base

    test_engine = create_engine(
        TEST_DB_URL,
        connect_args={"check_same_thread": False} if TEST_DB_URL.startswith("sqlite") else {},
    )
    _Base.metadata.create_all(bind=test_engine)
    Session = sessionmaker(bind=test_engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        _Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture
def real_png_bytes():
    """
    A genuine PNG. Tests that exercise the image pipeline need real bytes —
    validate_file rejects a placeholder string, which is correct behaviour at
    a trust boundary and must not be relaxed to make a test pass.
    """
    import io
    buf = io.BytesIO()
    Image.new("RGB", (64, 32), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()
