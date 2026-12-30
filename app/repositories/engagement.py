"""Reviews and support tickets repositories."""
from __future__ import annotations

from sqlalchemy import func, select

from app.database.models import Review, SupportMessage, SupportTicket
from app.database.models.enums import ReviewStatus, TicketStatus


class ReviewRepository:
    def __init__(self, session):
        self.session = session

    async def by_id(self, review_id: int) -> Review | None:
        return await self.session.get(Review, review_id)

    async def by_appointment(self, appointment_id: int) -> Review | None:
        return await self.session.scalar(select(Review).where(Review.appointment_id == appointment_id))

    async def for_business(self, business_id: int, *, approved_only: bool = True) -> list[Review]:
        stmt = select(Review).where(Review.business_id == business_id, Review.deleted_at.is_(None))
        if approved_only:
            stmt = stmt.where(Review.status == ReviewStatus.APPROVED)
        return list((await self.session.execute(stmt.order_by(Review.created_at.desc()))).scalars())

    async def rating_summary(self, business_id: int) -> tuple[float, int]:
        val = await self.session.scalar(
            select(func.avg(Review.rating), func.count(Review.id)).where(
                Review.business_id == business_id,
                Review.status == ReviewStatus.APPROVED,
                Review.deleted_at.is_(None),
            )
        )
        if val and val[1]:
            return round(float(val[0]), 1), int(val[1])
        return 0.0, 0


class SupportRepository:
    def __init__(self, session):
        self.session = session

    async def by_id(self, ticket_id: int) -> SupportTicket | None:
        return await self.session.get(SupportTicket, ticket_id)

    async def tickets(self, *, user_id: int | None = None, status: TicketStatus | None = None,
                      limit: int = 50, offset: int = 0) -> list[SupportTicket]:
        stmt = select(SupportTicket)
        if user_id is not None:
            stmt = stmt.where(SupportTicket.user_id == user_id)
        if status:
            stmt = stmt.where(SupportTicket.status == status)
        return list((await self.session.execute(
            stmt.order_by(SupportTicket.created_at.desc()).limit(limit).offset(offset)
        )).scalars())

    async def message(self, message_id: int) -> SupportMessage | None:
        return await self.session.get(SupportMessage, message_id)
