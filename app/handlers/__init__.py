"""Router aggregation with explicit inclusion order."""
from __future__ import annotations

from aiogram import Dispatcher

from app.handlers import business, common, customer, superadmin, support


def setup_handlers(dp: Dispatcher) -> None:
    dp.include_router(common.start.router)
    dp.include_router(customer.booking.router)
    dp.include_router(customer.profile.router)
    dp.include_router(business.registration.router)
    dp.include_router(business.panel.router)
    dp.include_router(business.services.router)
    dp.include_router(business.schedule.router)
    dp.include_router(business.bookings.router)
    dp.include_router(superadmin.panel.router)
    dp.include_router(superadmin.broadcast.router)
    dp.include_router(support.tickets.router)
