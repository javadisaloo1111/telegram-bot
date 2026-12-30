"""Verified reviews, moderation, owner replies and abuse reports."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.database.base import utcnow
from app.database.models import Review, ReviewReport, User
from app.database.models.enums import (
    AppointmentStatus,
    NotificationKind,
    ReportStatus,
    ReviewStatus,
)
from app.repositories import (
    AppointmentRepository,
    BusinessRepository,
    ReviewRepository,
    SystemRepository,
)
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import AccessDeniedError, NotFoundError, PolicyError, ValidationError


class ReviewService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.reviews = ReviewRepository(session)
        self.appts = AppointmentRepository(session)
        self.biz = BusinessRepository(session)
        self.system = SystemRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def eligible_appointments(self, user_id: int) -> list:
        from sqlalchemy import select

        from app.database.models import Appointment
        rows = list((await self.session.execute(
            select(Appointment).where(
                Appointment.user_id == user_id,
                Appointment.status == AppointmentStatus.COMPLETED,
            ).order_by(Appointment.start_at.desc()).limit(50)
        )).scalars())
        result = []
        for appt in rows:
            if await self.reviews.by_appointment(appt.id) is None:
                result.append(appt)
        return result

    async def create(self, appointment_id: int, actor: User, rating: int,
                     text: str | None = None) -> Review:
        appt = await self.appts.get(appointment_id)
        if not appt or appt.user_id != actor.id:
            raise AccessDeniedError("فقط صاحب رزرو می‌تواند نظر ثبت کند.")
        if appt.status != AppointmentStatus.COMPLETED:
            raise PolicyError("پس از تکمیل رزرو می‌توانید نظر ثبت کنید.")
        if await self.reviews.by_appointment(appointment_id):
            raise PolicyError("شما قبلاً برای این رزرو نظر ثبت کرده‌اید.")
        if not 1 <= int(rating) <= 5:
            raise ValidationError("امتیاز باید عددی بین ۱ تا ۵ باشد.")
        business = await self.biz.get(appt.business_id)
        settings = await self.biz.settings(appt.business_id)
        if business and not settings.reviews_enabled:
            raise PolicyError("امتیازدهی برای این کسب‌وکار فعال نیست.")
        status = ReviewStatus.PENDING if settings.review_moderation_required else ReviewStatus.APPROVED
        review = Review(
            business_id=appt.business_id, appointment_id=appointment_id,
            user_id=actor.id, rating=int(rating), text=(text or "").strip()[:2000] or None,
            status=status,
        )
        self.session.add(review)
        await self.session.flush()
        await self.audit.record(actor=actor, action="review.create", entity_type="review",
                                entity_id=review.id, business_id=appt.business_id,
                                details={"rating": review.rating})
        from app.database.models import BusinessOwner
        owners = list((await self.session.execute(
            select(BusinessOwner.user_id)
            .where(BusinessOwner.business_id == appt.business_id)
        )).scalars())
        for uid in set(owners):
            await self.system.enqueue_notification(
                user_id=uid, business_id=appt.business_id, kind=NotificationKind.NEW_REVIEW,
                text=f"⭐ نظر جدید ({review.rating}/۵) برای «{business.name if business else ''}» ثبت شد.",
            )
        return review

    async def edit(self, review_id: int, actor: User, rating: int, text: str | None) -> Review:
        review = await self.reviews.by_id(review_id)
        if not review or review.user_id != actor.id:
            raise AccessDeniedError("به این نظر دسترسی ندارید.")
        settings = await self.biz.settings(review.business_id)
        if utcnow() - review.created_at > timedelta(minutes=settings.review_edit_minutes):
            raise PolicyError("زمان ویرایش نظر به پایان رسیده است.")
        if not 1 <= int(rating) <= 5:
            raise ValidationError("امتیاز باید بین ۱ تا ۵ باشد.")
        review.rating = int(rating)
        review.text = (text or "").strip()[:2000] or None
        await self.session.flush()
        return review

    async def moderate(self, review_id: int, status: ReviewStatus) -> Review:
        await self.access.require_super_admin()
        review = await self.reviews.by_id(review_id)
        if not review:
            raise NotFoundError("نظر یافت نشد.")
        review.status = status
        await self.session.flush()
        await self.audit.record(actor=self.actor, action=f"review.moderate.{status.value}",
                                entity_type="review", entity_id=review_id,
                                business_id=review.business_id)
        return review

    async def owner_reply(self, review_id: int, actor: User, reply: str) -> Review:
        await self.access.require_business_owner((await self.reviews.by_id(review_id)).business_id, actor)
        review = await self.reviews.by_id(review_id)
        reply = (reply or "").strip()
        if not reply or len(reply) > 2000:
            raise ValidationError("متن پاسخ نامعتبر است.")
        review.owner_reply = reply
        review.owner_reply_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=actor, action="review.reply", entity_type="review",
                                entity_id=review_id, business_id=review.business_id)
        return review

    async def report(self, review_id: int, actor: User, reason: str) -> ReviewReport:
        review = await self.reviews.by_id(review_id)
        if not review:
            raise NotFoundError("نظر یافت نشد.")
        reason = (reason or "").strip()
        if not reason or len(reason) > 500:
            raise ValidationError("دلیل گزارش را وارد کنید.")
        existing = await self.session.scalar(
            select(ReviewReport).where(
                ReviewReport.review_id == review_id, ReviewReport.reporter_user_id == actor.id
            )
        )
        if existing:
            raise PolicyError("شما قبلاً این نظر را گزارش کرده‌اید.")
        rep = ReviewReport(review_id=review_id, reporter_user_id=actor.id, reason=reason)
        self.session.add(rep)
        await self.session.flush()
        await self.audit.record(actor=actor, action="review.report", entity_type="review",
                                entity_id=review_id, business_id=review.business_id)
        return rep

    async def resolve_report(self, report_id: int, status: ReportStatus) -> None:
        await self.access.require_super_admin()
        rep = await self.session.get(ReviewReport, report_id)
        if not rep:
            raise NotFoundError("گزارش یافت نشد.")
        rep.status = status
        if status == ReportStatus.RESOLVED:
            review = await self.reviews.by_id(rep.review_id)
            if review:
                review.status = ReviewStatus.REJECTED
        await self.session.flush()
        await self.audit.record(actor=self.actor, action="review.resolve_report",
                                entity_type="review_report", entity_id=report_id)
