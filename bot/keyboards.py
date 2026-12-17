"""Keyboard generators for the booking dialog (stages 1 and 3).

Most keyboards are inline (callback buttons), but the main menu is a
Reply keyboard of command buttons since task #46.
"""

import math
from typing import Iterable, List

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.repository import Booking, BookingRepository, Master, Service

#: How many date buttons are shown on one pagination page.
DATES_PER_PAGE = 2

#: How many time slot buttons are shown per row.
SLOTS_PER_ROW = 3

#: Callback data of the "Назад" button on the dates step (back to services).
BACK_TO_SERVICES = "back:services"

#: Callback data of the "Назад" button on the time step (back to dates).
BACK_TO_DATES = "back:dates"

#: Callback data of the "Отмена" button on the contact input steps (task #40).
CANCEL_INPUT = "cancel:input"

#: Callback data prefix of the cancel buttons on the bookings list
#: (task #45): ``cancel_booking:<booking_id>`` per booking.
CANCEL_BOOKING_PREFIX = "cancel_booking:"

#: Callback data of the "Записаться" button on the main menu (task #41).
START_BOOK = "start:book"

#: Texts of the main-command buttons on the Reply keyboard (task #46).
#: The button text is what the user sends back, so the handlers in
#: ``bot.handlers`` match the incoming message text against them.
REPLY_BOOK_TEXT = "📅 Записаться"
REPLY_BOOKINGS_TEXT = "📋 Мои записи"
REPLY_HELP_TEXT = "ℹ️ Помощь"

#: Text of the "Поделиться контактом" button on the phone input step
#: (task #55). The button shares the user's Telegram contact, so the bot
#: receives the phone number without any manual typing.
REPLY_SHARE_CONTACT_TEXT = "📱 Поделиться контактом"

#: Callback data prefix of the field edit buttons on the confirmation card
#: (task #42).
EDIT_FIELD_PREFIX = "edit:"

#: Callback data of the "Изменить" button on the confirmation card
#: (task #48): it opens the field selection keyboard instead of showing
#: every edit button on the card itself.
EDIT_MENU = "edit:menu"

#: Callback data of the "Назад" button on the field selection keyboard
#: (task #48): returns to the confirmation card without editing anything.
BACK_TO_CONFIRM = "back:confirm"

#: Callback data of the "edit field" buttons on the confirmation card
#: (task #42): one per bookable parameter.
EDIT_SERVICE = "edit:service"
EDIT_DATE = "edit:date"
EDIT_TIME = "edit:time"
EDIT_NAME = "edit:name"
EDIT_PHONE = "edit:phone"

#: All field edit buttons of the confirmation card (task #42).
EDITABLE_FIELDS = (EDIT_SERVICE, EDIT_DATE, EDIT_TIME, EDIT_NAME, EDIT_PHONE)

#: Human-readable labels of the field selection keyboard (task #48).
EDIT_FIELD_LABELS = {
    EDIT_SERVICE: "✏️ Услуга",
    EDIT_DATE: "📅 Дата",
    EDIT_TIME: "🕒 Время",
    EDIT_NAME: "✏️ Имя",
    EDIT_PHONE: "📞 Телефон",
}

#: Callback data prefix of the master buttons on the master selection
#: keyboard (task #56): ``master:<master_id>`` per master.
MASTER_PREFIX = "master:"

#: Callback data of the "Добавить дату" button on the master dates view
#: (task #56): the dialog asks for a working date next.
MSCHED_ADD_DATE = "msched:adddate"

#: Callback data prefix of the date buttons on the master dates view
#: (task #56): ``msched:date:<date>`` opens the slots of that date.
MSCHED_DATE_PREFIX = "msched:date:"

#: Callback data prefix of the "Добавить слот" button on the slots view
#: (task #56): ``msched:addslot:<date>`` asks for a new time slot.
MSCHED_ADD_SLOT_PREFIX = "msched:addslot:"

#: Callback data prefix of the slot delete buttons on the slots view
#: (task #56): ``msched:delslot:<date>:<time>`` removes one slot.
MSCHED_DEL_SLOT_PREFIX = "msched:delslot:"

#: Callback data of the "Назад" button on the slots view: back to the
#: master dates view (task #56).
MSCHED_BACK_TO_DATES = "msched:dates"

#: Callback data of the "Назад" button on the master dates view: back to
#: the master selection (task #56).
MSCHED_BACK_TO_MASTERS = "msched:masters"


def _back_button(callback_data: str) -> InlineKeyboardButton:
    """The shared "Назад" button used on steps after the first one (task #37)."""
    return InlineKeyboardButton(text="Назад", callback_data=callback_data)


def services_keyboard(services: Iterable[Service]) -> InlineKeyboardMarkup:
    """One button per service; title and price are on the button."""
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=f"{service.title} — {service.price} ₽",
                callback_data=f"service:{service.id}",
            )
        ]
        for service in services
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def service_masters_keyboard(masters: Iterable[Master]) -> InlineKeyboardMarkup:
    """One button per master of the chosen service (task #57).

    Shown on the master selection step that follows the service choice:
    the ``masters`` iterable must already be filtered by the chosen
    service (handlers pass ``repo.get_masters_by_service(service_id)``).
    Every button carries ``master:<master_id>`` as its callback data and
    shows the master's name; the trailing "Назад" button (task #37 rule:
    every step but the first one) returns to the services list.
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=master.name, callback_data=f"{MASTER_PREFIX}{master.id}"
            )
        ]
        for master in masters
    ]
    rows.append([_back_button(BACK_TO_SERVICES)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def dates_keyboard(
    dates: Iterable[str],
    page: int = 0,
    per_page: int = DATES_PER_PAGE,
) -> InlineKeyboardMarkup:
    """Paginated keyboard of dates: ``per_page`` buttons plus prev/next."""
    all_dates = sorted(dates)
    pages = max(1, math.ceil(len(all_dates) / per_page))
    page = min(max(page, 0), pages - 1)

    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=date, callback_data=f"date:{date}")]
        for date in all_dates[page * per_page : (page + 1) * per_page]
    ]

    navigation: List[InlineKeyboardButton] = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(text="« Назад", callback_data=f"dates_page:{page - 1}")
        )
    if page < pages - 1:
        navigation.append(
            InlineKeyboardButton(text="Вперёд »", callback_data=f"dates_page:{page + 1}")
        )
    if navigation:
        rows.append(navigation)
    # Task #37: the dates step is not the first one, add a "Назад" button.
    rows.append([_back_button(BACK_TO_SERVICES)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu_reply_keyboard() -> ReplyKeyboardMarkup:
    """Main menu as a Reply keyboard of the primary command buttons (task #46).

    Replaces the inline main menu of task #41: every button is an aiogram
    ``KeyboardButton`` whose text doubles as the trigger for the matching
    text handler, and the keyboard is built with ``resize_keyboard=True``
    so Telegram squeezes it to fit the screen. The "Записаться", "Мои
    записи" and "Помощь" buttons start the booking flow, list the user's
    bookings and show the help text respectively.
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=REPLY_BOOK_TEXT)],
            [KeyboardButton(text=REPLY_BOOKINGS_TEXT)],
            [KeyboardButton(text=REPLY_HELP_TEXT)],
        ],
        resize_keyboard=True,
    )


def share_contact_reply_keyboard() -> ReplyKeyboardMarkup:
    """Reply keyboard with the "Поделиться контактом" button (task #55).

    Shown on the phone input step so the client can send their phone as a
    Telegram contact instead of typing it: the single
    ``KeyboardButton(request_contact=True)`` makes Telegram attach the
    user's contact (carrying ``phone_number``) to the message. Manual text
    input keeps working next to the button; the keyboard is one-time and
    is removed explicitly once the phone is collected.
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text=REPLY_SHARE_CONTACT_TEXT, request_contact=True
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def confirm_keyboard() -> InlineKeyboardMarkup:
    """Buttons of the booking confirmation card (task #36 + #42 + #48).

    Task #48: the per-field edit buttons of task #42 are no longer shown
    on the card itself. A single "Изменить" button (``EDIT_MENU``) is
    added next to "Подтвердить"/"Отменить"; pressing it opens the field
    selection keyboard of :func:`edit_field_keyboard`, so the editing
    options stay hidden until the client asks for them.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Подтвердить", callback_data="confirm:yes"),
                InlineKeyboardButton(text="Отменить", callback_data="confirm:cancel"),
                InlineKeyboardButton(text="✏️ Изменить", callback_data=EDIT_MENU),
            ]
        ]
    )


def edit_field_keyboard() -> InlineKeyboardMarkup:
    """Field selection keyboard of the confirmation card (task #48).

    Shown after the client presses "Изменить": one button per editable
    booking parameter (service, date, time, name, phone) laid out in rows
    of two, plus a "Назад" button (``BACK_TO_CONFIRM``) that returns to
    the confirmation card without touching any field.
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=EDIT_FIELD_LABELS[field], callback_data=field
            )
            for field in EDITABLE_FIELDS[i : i + 2]
        ]
        for i in range(0, len(EDITABLE_FIELDS), 2)
    ]
    rows.append([_back_button(BACK_TO_CONFIRM)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cancel_keyboard() -> InlineKeyboardMarkup:
    """Keyboard with the single "Отмена" button for the contact input steps
    (name and phone) so the client can drop the dialog (task #40)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отмена", callback_data=CANCEL_INPUT)]
        ]
    )


def cancel_bookings_keyboard(bookings: Iterable[Booking]) -> InlineKeyboardMarkup:
    """One "cancel" button per booking for the bookings list (task #45).

    Every button carries ``cancel_booking:<booking_id>`` as its callback
    data so the handler can cancel exactly the pressed record; the button
    text names the service, date and time of the booking. Bookings that
    were not saved yet (no ``booking_id``) are skipped.
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=(
                    f"❌ Отменить: {booking.service_title} — "
                    f"{booking.date} {booking.time}"
                ),
                callback_data=f"{CANCEL_BOOKING_PREFIX}{booking.booking_id}",
            )
        ]
        for booking in bookings
        if booking.booking_id is not None
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def slots_keyboard(slots: Iterable[str]) -> InlineKeyboardMarkup:
    """Time slot buttons laid out in rows of ``SLOTS_PER_ROW``."""
    buttons = [
        InlineKeyboardButton(text=slot, callback_data=f"time:{slot}")
        for slot in slots
    ]
    rows: List[List[InlineKeyboardButton]] = [
        buttons[i : i + SLOTS_PER_ROW] for i in range(0, len(buttons), SLOTS_PER_ROW)
    ]
    # Task #37: the time step follows the dates one, add a "Назад" button.
    rows.append([_back_button(BACK_TO_DATES)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# -- convenience builders used by handlers ------------------------------------


def build_services_keyboard(repo: BookingRepository) -> InlineKeyboardMarkup:
    return services_keyboard(repo.get_services())


def build_service_masters_keyboard(
    repo: BookingRepository, service_id: str
) -> InlineKeyboardMarkup:
    """Master selection keyboard for the chosen service (task #57).

    Filters the registered masters down to the ones who provide
    ``service_id`` via ``repo.get_masters_by_service`` before building the
    buttons, so a master never appears for a service he does not perform.
    """
    return service_masters_keyboard(repo.get_masters_by_service(service_id))


def build_dates_keyboard(repo: BookingRepository, page: int = 0) -> InlineKeyboardMarkup:
    return dates_keyboard(repo.get_dates(), page=page)


def build_slots_keyboard(repo: BookingRepository, date: str) -> InlineKeyboardMarkup:
    return slots_keyboard(repo.get_slots(date))


# -- Master schedule keyboards, task #56 -----------------------------------------


def masters_keyboard(masters: Iterable[Master]) -> InlineKeyboardMarkup:
    """One button per master for the schedule management dialog (task #56).

    Every button carries ``master:<master_id>`` as its callback data and
    shows the master's name, so the handler knows exactly which master was
    picked. An empty iterable yields a keyboard with no buttons.
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=master.name, callback_data=f"{MASTER_PREFIX}{master.id}"
            )
        ]
        for master in masters
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def master_dates_keyboard(repo: BookingRepository, master_id: str) -> InlineKeyboardMarkup:
    """Working dates of the master plus management buttons (task #56).

    One ``msched:date:<date>`` button per working date (the dates come
    from ``repo.get_master_dates``), a "Добавить дату" button
    (``MSCHED_ADD_DATE``) and a "Назад" button returning to the master
    selection (``MSCHED_BACK_TO_MASTERS``).
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=date, callback_data=f"{MSCHED_DATE_PREFIX}{date}"
            )
        ]
        for date in repo.get_master_dates(master_id)
    ]
    rows.append(
        [
            InlineKeyboardButton(text="➕ Добавить дату", callback_data=MSCHED_ADD_DATE),
            _back_button(MSCHED_BACK_TO_MASTERS),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def master_date_keyboard(
    repo: BookingRepository, master_id: str, date: str
) -> InlineKeyboardMarkup:
    """Time slots of one master date with delete buttons (task #56).

    Every slot is a ``msched:delslot:<date>:<time>`` button so the pressed
    slot can be removed directly; below it are the "Добавить слот" button
    (``msched:addslot:<date>``) and the "Назад" button returning to the
    master dates view (``MSCHED_BACK_TO_DATES``).
    """
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=f"❌ {slot}",
                callback_data=f"{MSCHED_DEL_SLOT_PREFIX}{date}:{slot}",
            )
        ]
        for slot in repo.get_master_slots(master_id, date)
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="➕ Добавить слот", callback_data=f"{MSCHED_ADD_SLOT_PREFIX}{date}"
            ),
            _back_button(MSCHED_BACK_TO_DATES),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_masters_keyboard(repo: BookingRepository) -> InlineKeyboardMarkup:
    return masters_keyboard(repo.get_masters())


def build_master_dates_keyboard(repo: BookingRepository, master_id: str) -> InlineKeyboardMarkup:
    return master_dates_keyboard(repo, master_id)


def build_master_date_keyboard(
    repo: BookingRepository, master_id: str, date: str
) -> InlineKeyboardMarkup:
    return master_date_keyboard(repo, master_id, date)
