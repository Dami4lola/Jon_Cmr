"""
Background scheduler for automatic SMS reminders
"""
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session, select
from sqlalchemy.orm import selectinload

from ..config import settings
from ..database import engine
from ..models import Company, Job, SmsLog
from ..tenancy import scope_to_company
from .auth_lookup import active_company_ids
from .sms import send_job_reminder

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def check_and_send_reminders():
    """Send SMS reminders for every active company's upcoming jobs, one company at a time."""
    with Session(engine) as session:
        company_ids = active_company_ids(session)
    for company_id in company_ids:
        try:
            _send_company_reminders(company_id)
        except Exception:
            logger.exception("SMS reminders failed for company %s", company_id)


def _send_company_reminders(company_id: int):
    with Session(engine) as session:
        scope_to_company(session, company_id)
        company = session.get(Company, company_id)
        now = datetime.now(ZoneInfo(company.timezone))
        cutoff_date = (now + timedelta(hours=settings.SMS_REMINDER_HOURS_BEFORE)).date()
        today = now.date()

        jobs = session.exec(
            select(Job)
            .options(selectinload(Job.client))
            .where(Job.start_date >= today)
            .where(Job.start_date <= cutoff_date)
            .where(Job.is_completed == False)
        ).all()

        sent_count = 0
        for job in jobs:
            if not job.client or not job.client.phone_number:
                continue

            existing = session.exec(
                select(SmsLog).where(
                    SmsLog.job_id == job.id,
                    SmsLog.status == "sent",
                )
            ).first()
            if existing:
                continue

            scheduled_date_str = job.start_date.strftime("%B %d, %Y")
            time_str = job.scheduled_time.strftime("%I:%M %p") if job.scheduled_time else None
            job_address = job.get_job_address()

            sid, body = send_job_reminder(
                company_name=company.name,
                client_name=job.client.name,
                client_phone=job.client.phone_number,
                job_title=job.title,
                job_address=job_address,
                scheduled_date=scheduled_date_str,
                scheduled_time=time_str,
            )

            log = SmsLog(
                job_id=job.id,
                client_id=job.client_id,
                phone_number=job.client.phone_number,
                message_body=body,
                status="sent" if sid else "failed",
                twilio_sid=sid,
                error_message=None if sid else "Send failed",
                sent_at=datetime.utcnow() if sid else None,
            )
            session.add(log)
            if sid:
                sent_count += 1

        session.commit()
        if sent_count:
            logger.info(f"SMS reminders sent for company {company_id}: {sent_count}")


def start_scheduler():
    scheduler.add_job(
        check_and_send_reminders,
        IntervalTrigger(minutes=15),
        id="sms_reminder_check",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("SMS reminder scheduler started (checking every 15 minutes)")
