"""FSM state groups. Persisted in Redis so restarts never lose in-progress flows."""
from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class BusinessRegistration(StatesGroup):
    owner_name = State()
    name = State()
    category = State()
    description = State()
    phone = State()
    city = State()
    address = State()
    location = State()
    owner_photo = State()
    cover_photo = State()
    gallery = State()
    instagram = State()
    social = State()
    website = State()
    rules = State()
    booking_rules = State()
    preview = State()
    edit_field = State()


class ServiceWizard(StatesGroup):
    title = State()
    description = State()
    category = State()
    duration = State()
    price_mode = State()
    price = State()
    photo = State()
    buffer = State()
    capacity = State()
    active = State()
    online = State()
    sort_order = State()
    preview = State()


class ScheduleWizard(StatesGroup):
    toggle_day = State()
    interval_start = State()
    interval_end = State()
    interval_capacity = State()
    step_minutes = State()
    break_start = State()
    break_end = State()
    holiday_date = State()
    holiday_remove = State()
    override_date = State()
    override_open = State()
    override_start = State()
    override_end = State()
    override_capacity = State()
    override_block = State()


class BookingFlow(StatesGroup):
    service = State()
    date = State()
    time = State()
    name = State()
    phone = State()
    summary = State()
    waitlist = State()


class AppointmentFlow(StatesGroup):
    reschedule_date = State()
    reschedule_time = State()
    manual_service = State()
    manual_date = State()
    manual_time = State()
    manual_name = State()
    manual_phone = State()
    note = State()


class ProfileEdit(StatesGroup):
    field = State()
    phone = State()
    name = State()
    first_name = State()
    last_name = State()
    gallery_photo = State()
    business_setting_value = State()


class SupportFlow(StatesGroup):
    category = State()
    message = State()
    reply = State()


class BroadcastFlow(StatesGroup):
    audience = State()
    content = State()
    filter_value = State()
    preview = State()


class AdminFlow(StatesGroup):
    booking_search = State()
    customer_search = State()
    admin_search = State()
    grant_admin_id = State()
    search = State()
    setting_value = State()
    note = State()
    broadcast_content = State()
    broadcast_filter = State()
    broadcast_media = State()


class ReviewFlow(StatesGroup):
    rating = State()
    text = State()
