"""User, role and admin access repositories."""
from __future__ import annotations

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import selectinload

from app.database.models import AdminPermission, AdminUser, User, UserRole
from app.database.models.enums import AdminPermission as AdminPermissionEnum
from app.database.models.enums import UserRole as UserRoleEnum
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    async def by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)
    model = User

    async def by_telegram_id(self, telegram_id: int) -> User | None:
        res = await self.session.execute(
            select(User).where(User.telegram_id == telegram_id).options(selectinload(User.roles))
        )
        return res.scalar_one_or_none()

    async def get_or_create(
        self, telegram_id: int, *, username: str | None = None,
        first_name: str | None = None, last_name: str | None = None,
        language_code: str = "fa",
    ) -> tuple[User, bool]:
        user = await self.by_telegram_id(telegram_id)
        if user:
            changed = False
            for field, value in (("username", username), ("first_name", first_name),
                                 ("last_name", last_name), ("language_code", language_code)):
                if value is not None and getattr(user, field) != value:
                    setattr(user, field, value)
                    changed = True
            if changed:
                await self.session.flush()
            return user, False
        user = User(
            telegram_id=telegram_id, username=username, first_name=first_name,
            last_name=last_name, language_code=language_code,
        )
        self.session.add(user)
        await self.session.flush()
        await self.grant_role(user.id, UserRoleEnum.CUSTOMER)
        await self.session.refresh(user)
        return user, True

    async def grant_role(self, user_id: int, role: UserRoleEnum) -> None:
        exists = await self.session.scalar(
            select(UserRole.id).where(UserRole.user_id == user_id, UserRole.role == role)
        )
        if not exists:
            self.session.add(UserRole(user_id=user_id, role=role))
            await self.session.flush()

    async def revoke_role(self, user_id: int, role: UserRoleEnum) -> None:
        await self.session.execute(
            delete(UserRole).where(UserRole.user_id == user_id, UserRole.role == role)
        )
        await self.session.flush()

    async def search(self, query: str | None = None, *, limit: int = 50, offset: int = 0) -> list[User]:
        stmt = select(User).options(selectinload(User.roles)).order_by(User.id.desc())
        if query:
            q = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    User.first_name.ilike(q), User.last_name.ilike(q),
                    User.username.ilike(q), User.phone.ilike(q),
                    User.telegram_id == (int(query) if query.strip().isdigit() else -1),
                )
            )
        stmt = stmt.limit(limit).offset(offset)
        return list((await self.session.execute(stmt)).scalars().unique())

    async def count(self) -> int:
        return int(await self.session.scalar(select(func.count(User.id)))) or 0

    async def admins(self) -> list[User]:
        stmt = (
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .where(UserRole.role == UserRoleEnum.SUPER_ADMIN)
            .options(selectinload(User.roles))
        )
        return list((await self.session.execute(stmt)).scalars().unique())

    async def is_super_admin(self, telegram_id: int) -> bool:
        user = await self.by_telegram_id(telegram_id)
        return bool(user and UserRoleEnum.SUPER_ADMIN in user.role_set)

    async def get_admin_record(self, telegram_id: int) -> AdminUser | None:
        res = await self.session.execute(
            select(AdminUser).where(AdminUser.telegram_id == telegram_id)
            .options(selectinload(AdminUser.permissions))
        )
        return res.scalar_one_or_none()

    async def add_admin(self, user: User, *, note: str | None = None,
                        created_by: int | None = None,
                        permissions: list[AdminPermissionEnum] | None = None) -> AdminUser:
        await self.grant_role(user.id, UserRoleEnum.SUPER_ADMIN)
        record = await self.get_admin_record(user.telegram_id)
        if record is None:
            record = AdminUser(
                user_id=user.id, telegram_id=user.telegram_id, note=note, created_by_user_id=created_by
            )
            self.session.add(record)
        else:
            record.is_active = True
            if note:
                record.note = note
        await self.session.flush()
        for perm in permissions or [AdminPermissionEnum.ALL]:
            if not any(p.permission == perm for p in record.permissions):
                self.session.add(AdminPermission(admin_user_id=record.id, permission=perm))
        await self.session.flush()
        return record

    async def remove_admin(self, telegram_id: int) -> bool:
        record = await self.get_admin_record(telegram_id)
        if record is None:
            return False
        await self.revoke_role(record.user_id, UserRoleEnum.SUPER_ADMIN)
        record.is_active = False
        await self.session.execute(
            delete(AdminPermission).where(AdminPermission.admin_user_id == record.id)
        )
        await self.session.flush()
        return True
