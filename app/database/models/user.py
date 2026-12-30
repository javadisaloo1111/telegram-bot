"""Users, role assignments and super-admin access control."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.database.base import (
    IdMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UTCDateTime,
    str_enum,
    utcnow,
)
from app.database.models.enums import AdminPermission, UserRole


class User(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    language_code: Mapped[str] = mapped_column(String(8), default="fa", nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_bot_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notification_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    roles: Mapped[list[UserRole]] = relationship(
        "UserRole", back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )
    admin_record: Mapped[AdminUser | None] = relationship(
        "AdminUser", back_populates="user", uselist=False, lazy="selectin",
        primaryjoin="User.id == AdminUser.user_id", foreign_keys="[AdminUser.user_id]",
    )

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.last_name) if p).strip() or "—"

    @property
    def role_set(self) -> set[UserRole]:
        return {r.role for r in self.roles}


class UserRole(Base, IdMixin):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role", name="uq_user_roles_user_role"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(str_enum(UserRole), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    user: Mapped[User] = relationship("User", back_populates="roles")


class AdminUser(Base, IdMixin, TimestampMixin):
    """Extra super admins beyond the numeric IDs configured in .env."""
    __tablename__ = "admin_users"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    user: Mapped[User] = relationship(
        "User", back_populates="admin_record",
        primaryjoin="AdminUser.user_id == User.id", foreign_keys=[user_id],
    )
    permissions: Mapped[list[AdminPermission]] = relationship(
        "AdminPermission", back_populates="admin", cascade="all, delete-orphan", lazy="selectin"
    )


class AdminPermission(Base, IdMixin):
    __tablename__ = "admin_permissions"
    __table_args__ = (UniqueConstraint("admin_user_id", "permission", name="uq_admin_permission"),)

    admin_user_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    permission: Mapped[AdminPermission] = mapped_column(str_enum(AdminPermission), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)

    admin: Mapped[AdminUser] = relationship("AdminUser", back_populates="permissions")
