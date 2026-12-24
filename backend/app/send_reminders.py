"""
Emails unread reminders to students who turned them on in Settings.

Run once a day from a scheduler: python -m app.send_reminders
"""
import logging
import smtplib
import ssl
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Notification, User
from app.db.session import SessionLocal
from app.services.goal_advisor import list_goals
from app.services.notification_engine import due_soon, refresh_due_notifications
from app.services.semester_guard import SemesterGuard

logger = logging.getLogger(__name__)

GOAL_ALERTS = ("falling_behind_target", "target_at_risk")
# The numbers in a goal alert describe the day it was made.
GOAL_ALERT_MAX_AGE = timedelta(days=7)
# shortcut: semesters have no end date, so "grades are missing" is guessed from
# how long ago the reminder appeared; use the real date once semesters have one.
GRADES_REMINDER_AFTER = timedelta(days=90)


def due_notifications(db: Session, user: User) -> list[Notification]:
    refresh_due_notifications(db, user)
    waiting = db.query(Notification).filter(
        Notification.student_id == user.id,
        Notification.read_at.is_(None),
        Notification.emailed_at.is_(None),
        Notification.type.in_((*GOAL_ALERTS, "enter_grades_reminder", "due_soon")),
    ).order_by(Notification.created_at).all()

    semester = SemesterGuard.advance_status(db, user)
    open_goals = {g.id for g in list_goals(db, user.id) if g.achieved_at is None}
    dates = due_soon(db, user)
    due = []
    for note in waiting:
        if note.type == "due_soon":
            if note.dedupe_key in dates:
                due.append(note)
            continue
        created = note.created_at
        if created.tzinfo is None:  # SQLite drops the timezone
            created = created.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - created
        if note.type in GOAL_ALERTS:
            if note.dedupe_key in open_goals and age <= GOAL_ALERT_MAX_AGE:
                due.append(note)
        elif note.dedupe_key == semester["label"] and semester["missing"] and age >= GRADES_REMINDER_AFTER:
            due.append(note)
    return due


def build_email(user: User, notes: list[Notification]) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = "Your AcademicSync reminders"
    message["From"] = settings.EMAIL_FROM or settings.SMTP_USER
    message["To"] = user.email
    app_url = settings.APP_URL.rstrip("/")
    lines = "\n".join(f"- {n.payload['message']}" for n in notes)
    message.set_content(
        f"Hi {user.full_name or 'there'},\n\n{lines}\n\n"
        f"Open AcademicSync: {app_url}/dashboard\n\n"
        f"You can turn these emails off in Settings: {app_url}/settings\n"
    )
    return message


def send_reminders(db: Session, smtp: smtplib.SMTP) -> tuple[int, int]:
    """Returns (sent, failed). One student's failure never stops the others."""
    sent = failed = 0
    user_ids = [row.id for row in db.query(User.id).filter(User.email_reminders.is_(True)).all()]
    for user_id in user_ids:
        try:
            user = db.get(User, user_id)
            notes = due_notifications(db, user) if user else []
            if not notes:
                continue
            smtp.send_message(build_email(user, notes))
            for note in notes:
                note.emailed_at = datetime.now(timezone.utc)
            db.commit()
            sent += 1
        except smtplib.SMTPServerDisconnected:
            raise  # nothing after this can be sent; the next run picks it up
        except Exception:
            logger.exception("Reminder email failed for student %s", user_id)
            db.rollback()
            failed += 1
    return sent, failed


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    if not settings.SMTP_HOST or not (settings.EMAIL_FROM or settings.SMTP_USER):
        logger.error("Set SMTP_HOST and EMAIL_FROM (or SMTP_USER) to send reminders.")
        return 1
    with SessionLocal() as db, smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        sent, failed = send_reminders(db, smtp)
    logger.info("Reminders sent: %s, failed: %s", sent, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
