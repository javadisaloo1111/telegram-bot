"""In-bot support ticket system with two-way messaging."""
from __future__ import annotations

from app.database.base import utcnow
from app.database.models import SupportMessage, SupportTicket, User
from app.database.models.enums import (
    NotificationKind,
    SenderRole,
    TicketCategory,
    TicketStatus,
)
from app.repositories import SupportRepository, SystemRepository, UserRepository
from app.services.access import AccessService
from app.services.audit_service import AuditService
from app.services.exceptions import AccessDeniedError, NotFoundError, ValidationError


class SupportService:
    def __init__(self, session, actor: User | None = None) -> None:
        self.session = session
        self.actor = actor
        self.support = SupportRepository(session)
        self.users = UserRepository(session)
        self.system = SystemRepository(session)
        self.access = AccessService(session, actor)
        self.audit = AuditService(session)

    async def create_ticket(self, actor: User, category: TicketCategory,
                            text: str, photo_file_id: str | None = None,
                            business_id: int | None = None) -> SupportTicket:
        if not (text or "").strip() and not photo_file_id:
            raise ValidationError("متن یا تصویر پیام را ارسال کنید.")
        ticket = SupportTicket(user_id=actor.id, category=category, business_id=business_id)
        self.session.add(ticket)
        await self.session.flush()
        self.session.add(SupportMessage(
            ticket_id=ticket.id, sender_user_id=actor.id, sender_role=SenderRole.CUSTOMER,
            text=(text or "").strip()[:4000] or None, photo_file_id=photo_file_id,
        ))
        await self.session.flush()
        for admin in await self.users.admins():
            await self.system.enqueue_notification(
                user_id=admin.id, kind=NotificationKind.SYSTEM_ALERT,
                text=f"🆘 درخواست پشتیبانی جدید #{ticket.id} ({category.value}) از {actor.full_name}",
            )
        await self.audit.record(actor=actor, action="ticket.create", entity_type="ticket",
                                entity_id=ticket.id, details={"category": category.value})
        return ticket

    async def reply(self, ticket_id: int, actor: User, text: str,
                    photo_file_id: str | None = None) -> SupportMessage:
        ticket = await self.support.by_id(ticket_id)
        if not ticket:
            raise NotFoundError("درخواست پشتیبانی یافت نشد.")
        is_admin = await self.access.is_super_admin(actor)
        if not is_admin and ticket.user_id != actor.id:
            raise AccessDeniedError("به این درخواست دسترسی ندارید.")
        if ticket.status == TicketStatus.CLOSED and not is_admin:
            raise ValidationError("این درخواست بسته شده است.")
        if not (text or "").strip() and not photo_file_id:
            raise ValidationError("متن یا تصویر پیام را ارسال کنید.")
        role = SenderRole.SUPER_ADMIN if is_admin else SenderRole.CUSTOMER
        msg = SupportMessage(
            ticket_id=ticket_id, sender_user_id=actor.id, sender_role=role,
            text=(text or "").strip()[:4000] or None, photo_file_id=photo_file_id,
        )
        self.session.add(msg)
        ticket.status = TicketStatus.ANSWERED if is_admin else TicketStatus.OPEN
        ticket.assigned_admin_id = actor.id if is_admin else ticket.assigned_admin_id
        await self.session.flush()
        target_user_id = ticket.user_id if is_admin else None
        if target_user_id:
            await self.system.enqueue_notification(
                user_id=target_user_id, kind=NotificationKind.TICKET_REPLY,
                text=f"💬 پاسخ جدید به درخواست پشتیبانی #{ticket_id}:\n{(text or 'تصویر ضمیمه شد')[:2000]}",
            )
        elif is_admin:
            owner = await self.users.by_id(ticket.user_id)
            if owner:
                await self.system.enqueue_notification(
                    user_id=owner.id, kind=NotificationKind.TICKET_REPLY,
                    text=f"💬 پاسخ پشتیبانی به درخواست #{ticket_id}:\n{(text or 'تصویر ضمیمه شد')[:2000]}",
                )
        return msg

    async def close(self, ticket_id: int, actor: User) -> SupportTicket:
        await self.access.require_super_admin()
        ticket = await self.support.by_id(ticket_id)
        if not ticket:
            raise NotFoundError("درخواست پشتیبانی یافت نشد.")
        ticket.status = TicketStatus.CLOSED
        ticket.closed_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=actor, action="ticket.close", entity_type="ticket",
                                entity_id=ticket_id)
        return ticket

    async def status(self, ticket_id: int, actor: User, status: TicketStatus) -> SupportTicket:
        await self.access.require_super_admin()
        ticket = await self.support.by_id(ticket_id)
        if not ticket:
            raise NotFoundError("درخواست پشتیبانی یافت نشد.")
        ticket.status = status
        if status == TicketStatus.CLOSED:
            ticket.closed_at = utcnow()
        await self.session.flush()
        await self.audit.record(actor=actor, action=f"ticket.status.{status.value}",
                                entity_type="ticket", entity_id=ticket_id)
        return ticket
