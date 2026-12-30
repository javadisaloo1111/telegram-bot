"""Internal support ticket system."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.database.base import IdMixin, TimestampMixin, UTCDateTime, str_enum, utcnow
from app.database.models.enums import SenderRole, TicketCategory, TicketStatus


class SupportTicket(Base, IdMixin, TimestampMixin):
    __tablename__ = "support_tickets"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    business_id: Mapped[int | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[TicketCategory] = mapped_column(str_enum(TicketCategory), nullable=False)
    status: Mapped[TicketStatus] = mapped_column(
        str_enum(TicketStatus), default=TicketStatus.OPEN, nullable=False, index=True
    )
    assigned_admin_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    messages: Mapped[list[SupportMessage]] = relationship(
        "SupportMessage", back_populates="ticket", cascade="all, delete-orphan",
        lazy="selectin", order_by="SupportMessage.created_at"
    )


class SupportMessage(Base, IdMixin):
    __tablename__ = "support_messages"

    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sender_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    sender_role: Mapped[SenderRole] = mapped_column(str_enum(SenderRole), nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    ticket: Mapped[SupportTicket] = relationship("SupportTicket", back_populates="messages")
