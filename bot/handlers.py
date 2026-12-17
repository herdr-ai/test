"""Command and callback handlers implementing the booking FSM dialog."""

import os
import re
from datetime import date as _date

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.filters.state import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.methods import SendMessage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from bot.keyboards import (
    BACK_TO_CONFIRM,
    BACK_TO_DATES,
    BACK_TO_SERVICES,
    CAL_DATE_PREFIX,
    CAL_MONTH_PREFIX,
    CANCEL_BOOKING_PREFIX,
    CANCEL_INPUT,
    EDIT_FIELD_PREFIX,
    EDIT_MENU,
    MASTER_PREFIX,
    MSCHED_ADD_DATE,
    MSCHED_ADD_SLOT_PREFIX,
    MSCHED_BACK_TO_DATES,
    MSCHED_BACK_TO_MASTERS,
    MSCHED_DATE_PREFIX,
    MSCHED_DEL_SLOT_PREFIX,
    REPLY_BOOKINGS_TEXT,
    REPLY_BOOK_TEXT,
    REPLY_HELP_TEXT,
    START_BOOK,
    build_dates_keyboard,
    build_master_date_keyboard,
    build_master_dates_keyboard,
    build_masters_keyboard,
    build_service_masters_keyboard,
    build_services_keyboard,
    build_slots_keyboard,
    calendar_keyboard,
    cancel_bookings_keyboard,
    cancel_keyboard,
    confirm_keyboard,
    edit_field_keyboard,
    main_menu_reply_keyboard,
    master_bookable_dates,
    share_contact_reply_keyboard,
    slots_keyboard,
)
from bot.repository import Booking, BookingRepository
from bot.states import BookingStates, MasterStates
from bot.validation import validate_name, validate_phone

router = Router(name="booking")


def _service_line(service) -> str:
    return f"{service.title} — {service.price} ₽"


def _booking_details(
    service, date: str, time: str, name: str, phone: str,
    master_name: str | None = None,
) -> str:
    """Shared textual details of a booking (card, user and admin messages).

    Task #57: the master of the booking is rendered right below the
    service line whenever it is known (``master_name`` is not None);
    bookings not tied to a master keep the old five-line layout.
    """
    master_line = f"Мастер: {master_name}\n" if master_name else ""
    return (
        f"Услуга: {_service_line(service)}\n"
        f"{master_line}"
        f"Дата: {date}\n"
        f"Время: {time}\n"
        f"Имя: {name}\n"
        f"Телефон: {phone}"
    )


def _admin_chat_id() -> str:
    """Chat id of the administrator chat (empty string if not configured)."""
    return os.environ.get("ADMIN_CHAT_ID", "").strip()


def _today() -> _date:
    """The date the inline calendar treats as "now" (task #58).

    Wrapped in a function so the cutoff between past and bookable days is
    injectable: the tests pin it to a fixed date instead of relying on the
    day the suite happens to run on.
    """
    return _date.today()


async def _redisplay_confirmation(
    message: Message,
    state: FSMContext,
    repo: BookingRepository,
    keyboard: InlineKeyboardMarkup | None = None,
) -> None:
    """Re-render the confirmation card from the current FSM data (task #42).

    Used both after the phone step and after a field has been edited: the
    FSM returns to ``confirming`` and every previously filled booking field
    is taken from the context, so nothing is lost on the way back.
    """
    data = await state.get_data()
    service = repo.get_service(data["service_id"])
    master_name = repo.get_master_name(data.get("master_id"))
    details = _booking_details(
        service, data["date"], data["time"], data["name"], data["phone"],
        master_name=master_name,
    )
    await state.set_state(BookingStates.confirming)
    await message.answer(
        f"Проверьте данные записи:\n{details}",
        reply_markup=keyboard or confirm_keyboard(),
    )


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    """/start: reset any unfinished dialog and greet the user.

    Task #46: the greeting comes with the Reply main-menu keyboard whose
    "Записаться"/"Мои записи"/"Помощь" buttons trigger the corresponding
    text handlers, replacing the inline keyboard of task #41.
    """
    await state.clear()
    await message.answer(
        "Здравствуйте! Я бот записи в барбершоп.\n"
        "Выберите действие на клавиатуре под сообщением.",
        reply_markup=main_menu_reply_keyboard(),
    )


@router.callback_query(F.data == START_BOOK)
async def on_start_book(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Записаться" button on the main menu: start the booking flow.

    Works from any state (including none): the dialog is reset and the
    services list with its keyboard is shown (task #41).
    """
    await state.clear()
    await state.set_state(BookingStates.choosing_service)
    await callback.message.edit_text(
        "Выберите услугу:", reply_markup=build_services_keyboard(repo)
    )
    await callback.answer()


#: Text of the /help answer: the list of commands available to the user.
HELP_TEXT = (
    "Я бот записи в барбершоп. Доступные команды:\n"
    "/start — главное меню\n"
    "/book — записаться\n"
    "/my_bookings — мои записи\n"
    "/back — шаг назад\n"
    "/schedule — расписание мастеров\n"
    "/help — эта справка"
)

#: Short description of the booking scenario shown by /help (task #47).
HELP_SCENARIO_TEXT = (
    "Как записаться:\n"
    "1. /book — выберите услугу\n"
    "2. выберите дату и свободное время\n"
    "3. укажите имя и телефон\n"
    "4. подтвердите запись на экране проверки\n"
    "Готовую запись можно отменить в /my_bookings."
)


def build_help_text(active_bookings: int) -> str:
    """Full /help answer: commands, scenario and the active bookings count.

    Task #47: the commands list (task #43) is extended with a short
    description of the booking scenario and with the number of the
    user's active bookings counted via
    ``repo.count_user_bookings``.
    """
    return (
        f"{HELP_TEXT}\n\n"
        f"{HELP_SCENARIO_TEXT}\n\n"
        f"Активных броней: {active_bookings}"
    )


@router.message(Command("help"))
async def cmd_help(message: Message, repo: BookingRepository) -> None:
    """/help: commands, booking scenario and the bookings count (task #43, #47).

    Works from any state of the dialog (including none) and does not
    touch the FSM context, so an unfinished booking is not lost. Task
    #47: the answer also contains the number of the user's active
    bookings, counted through ``repo.count_user_bookings``.
    """
    user_id = message.from_user.id if message.from_user else None
    active = repo.count_user_bookings(user_id) if user_id is not None else 0
    await message.answer(build_help_text(active))


@router.message(Command("book"))
async def cmd_book(message: Message, state: FSMContext, repo: BookingRepository) -> None:
    """/book: start the booking flow with the services list."""
    await state.set_state(BookingStates.choosing_service)
    await message.answer(
        "Выберите услугу:", reply_markup=build_services_keyboard(repo)
    )


@router.message(Command("my_bookings", "mybookings"))
async def cmd_my_bookings(message: Message, repo: BookingRepository) -> None:
    """/my_bookings: list the active bookings of the user (task #44).

    Works from any state of the dialog (including none) and does not touch
    the FSM context, so an unfinished booking is not lost. The old
    ``/mybookings`` spelling is kept as an alias. When the user has no
    active bookings, a notification is sent instead of the list. Task
    #45: every listed booking is offered with its "cancel" button.
    """
    user_id = message.from_user.id if message.from_user else None
    bookings = repo.get_user_bookings(user_id) if user_id is not None else []

    if not bookings:
        await message.answer(
            "У вас пока нет активных записей. "
            "Начать запись можно командой /book."
        )
        return

    lines = []
    for index, booking in enumerate(bookings, start=1):
        lines.append(
            f"{index}. {booking.service_title} — {booking.price} ₽\n"
            f"   {booking.date} в {booking.time}"
        )
        # task #57: the master of the booking is listed right below it
        master_name = repo.get_master_name(booking.master_id)
        if master_name:
            lines.append(f"   Мастер: {master_name}")
    await message.answer(
        "Ваши активные записи:\n" + "\n".join(lines),
        reply_markup=cancel_bookings_keyboard(bookings),
    )


# -- Reply-keyboard buttons of the main menu, task #46 -------------------------


@router.message(F.text == REPLY_BOOK_TEXT)
async def on_reply_book(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """"Записаться" button of the Reply keyboard: start the booking flow.

    Registered before the FSM state handlers, so it works from any state:
    the dialog is reset and the services list with its keyboard is shown
    (task #46).
    """
    await state.clear()
    await state.set_state(BookingStates.choosing_service)
    await message.answer(
        "Выберите услугу:", reply_markup=build_services_keyboard(repo)
    )


@router.message(F.text == REPLY_BOOKINGS_TEXT)
async def on_reply_bookings(message: Message, repo: BookingRepository) -> None:
    """"Мои записи" button of the Reply keyboard: list the user's bookings.

    Delegates to the /my_bookings handler so both entry points share the
    same output and neither of them touches the FSM context (task #46).
    """
    await cmd_my_bookings(message=message, repo=repo)


@router.message(F.text == REPLY_HELP_TEXT)
async def on_reply_help(message: Message, repo: BookingRepository) -> None:
    """"Помощь" button of the Reply keyboard: show the help text.

    Delegates to the /help handler; the FSM context is left untouched
    (task #46, task #47: the answer carries the bookings count too).
    """
    await cmd_help(message=message, repo=repo)


@router.callback_query(
    BookingStates.choosing_service, F.data.startswith("service:")
)
async def on_service_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Save the chosen service and ask for one of its masters (task #57).

    The next step is the master selection: only the masters who provide
    the chosen service are shown (``repo.get_masters_by_service``), and a
    service no master provides cannot be booked — the dialog stays on the
    services list in that case.
    """
    service_id = callback.data.split(":", 1)[1]
    service = repo.get_service(service_id)
    if service is None:
        await callback.answer("Такой услуги нет", show_alert=True)
        return
    if not repo.get_masters_by_service(service.id):
        await callback.answer(
            "Для этой услуги пока нет мастеров", show_alert=True
        )
        return
    await state.update_data(service_id=service.id)
    await state.set_state(BookingStates.choosing_master)
    await callback.message.edit_text(
        f"Услуга: {_service_line(service)}\nВыберите мастера:",
        reply_markup=build_service_masters_keyboard(repo, service.id),
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_master, F.data.startswith(MASTER_PREFIX)
)
async def on_booking_master_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Master pressed on the selection keyboard: save it and ask for a date.

    Task #57: the master must provide the chosen service — the very filter
    the selection keyboard was built with — otherwise the press is
    rejected with an alert. When the service was edited from the
    confirmation card (all the remaining fields are already collected),
    the picked master simply returns the dialog to the card instead of
    restarting the flow at the dates step.
    """
    master_id = callback.data.split(":", 1)[1]
    data = await state.get_data()
    service = repo.get_service(data.get("service_id", ""))
    if service is None or not any(
        master.id == master_id
        for master in repo.get_masters_by_service(service.id)
    ):
        await callback.answer(
            "Такой мастер не работает с этой услугой", show_alert=True
        )
        return
    await state.update_data(master_id=master_id)
    if {"date", "time", "name", "phone"} <= data.keys():
        # service edited on the confirmation card: back to the card (task #42)
        await _redisplay_confirmation(callback.message, state, repo)
        await callback.answer("Мастер обновлён")
        return
    await state.set_state(BookingStates.choosing_date)
    await callback.message.edit_text(
        f"Мастер: {repo.get_master_name(master_id)}\nВыберите дату:",
        # task #58: the dates step is an inline calendar filtered by the
        # picked master's bookable working dates
        reply_markup=calendar_keyboard(repo, master_id, today=_today()),
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_date, F.data.startswith(CAL_MONTH_PREFIX)
)
async def on_calendar_month(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Month navigation button of the inline calendar (task #58).

    ``cal:month:<year>:<month>`` re-renders the calendar for the requested
    month: the message is edited in place with the new month grid, while
    the FSM state and all collected booking data stay untouched. A broken
    or out-of-range payload is rejected with an alert.
    """
    parts = callback.data.removeprefix(f"{CAL_MONTH_PREFIX}:").split(":")
    try:
        year, month = int(parts[0]), int(parts[1])
        if not 1 <= month <= 12:
            raise ValueError(month)
        first_of_month = _date(year, month, 1)
    except (IndexError, ValueError):
        await callback.answer("Не удалось переключить месяц", show_alert=True)
        return
    data = await state.get_data()
    master_id = data.get("master_id")
    master_name = repo.get_master_name(master_id)
    text = (
        f"Мастер: {master_name}\nВыберите дату:"
        if master_name
        else "Выберите дату:"
    )
    await callback.message.edit_text(
        text,
        reply_markup=calendar_keyboard(
            repo, master_id or "", month=first_of_month, today=_today()
        ),
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_date, F.data.startswith(CAL_DATE_PREFIX)
)
async def on_calendar_date(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Day pressed on the inline calendar (task #58).

    The date is only accepted while it is one of the master's bookable
    working dates (not in the past and still holding free slots — the very
    filter the calendar was rendered with); anything else is rejected with
    an alert and the dialog stays on the calendar. A valid pick saves the
    date into the FSM context, moves the dialog to ``choosing_time`` and
    shows the master's free slots for that date.
    """
    date_str = callback.data.removeprefix(f"{CAL_DATE_PREFIX}:")
    data = await state.get_data()
    master_id = data.get("master_id")
    bookable = master_bookable_dates(repo, master_id or "", today=_today())
    if date_str not in bookable:
        await callback.answer("На эту дату нет свободных слотов", show_alert=True)
        return
    await state.update_data(date=date_str)
    await state.set_state(BookingStates.choosing_time)
    slots = repo.get_master_slots(master_id, date_str)
    await callback.message.edit_text(
        f"Дата: {date_str}\nВыберите свободное время:",
        reply_markup=slots_keyboard(slots),
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_time, F.data.startswith("time:")
)
async def on_time_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    """Save the chosen time and move to the name input step."""
    time_slot = callback.data.split(":", 1)[1]
    await state.update_data(time=time_slot)
    await state.set_state(BookingStates.entering_name)
    await callback.message.edit_text(
        "Укажите ваше имя:", reply_markup=cancel_keyboard()
    )
    await callback.answer()


@router.message(BookingStates.entering_name)
async def on_name_entered(message: Message, state: FSMContext) -> None:
    """Validate the name; re-ask while it is invalid."""
    name = validate_name(message.text or "")
    if name is None:
        await message.answer(
            "Имя некорректно. Введите имя буквами, "
            "от 2 до 64 символов (без цифр):"
        )
        return
    await state.update_data(name=name)
    await state.set_state(BookingStates.entering_phone)
    await _ask_phone_with_keyboard(message)


#: Prompt shown on the phone input step (task #55).
PHONE_STEP_TEXT = "Укажите ваш телефон в формате +79991234567:"


async def _ask_phone_with_keyboard(message: Message) -> None:
    """Render the phone input step (task #55).

    Two messages are sent: the prompt with the inline "Отмена" button of
    task #40, then the "Поделиться контактом" Reply keyboard so the client
    can share their Telegram contact instead of typing the number. Manual
    text input keeps working alongside the button.
    """
    await message.answer(PHONE_STEP_TEXT, reply_markup=cancel_keyboard())
    await message.answer(
        "Или нажмите «Поделиться контактом» — телефон подставится автоматически:",
        reply_markup=share_contact_reply_keyboard(),
    )


@router.message(BookingStates.entering_phone, F.contact)
async def on_phone_contact_shared(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """Phone received via the "Поделиться контактом" button (task #55).

    The ``phone_number`` is extracted from the shared contact, normalized
    and validated through ``bot.validation.validate_phone`` (the same rule
    as for manually typed numbers), then the confirmation card is shown.
    The reply keyboard is removed with ``ReplyKeyboardRemove`` so the
    button does not linger in the chat. Manual text input is preserved:
    :func:`on_phone_entered` still handles typed numbers.
    """
    phone = validate_phone(message.contact.phone_number)
    if phone is None:
        # an unusable contact (e.g. no phone in it): re-ask, the keyboard
        # stays because we are still on the phone step
        await message.answer(
            "Не удалось определить телефон из контакта. "
            "Введите номер в формате +79991234567 текстом или поделитесь "
            "контактом ещё раз:",
            reply_markup=share_contact_reply_keyboard(),
        )
        return

    await state.update_data(phone=phone)
    await message.answer(
        "✅ Контакт получен, телефон сохранён.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await _redisplay_confirmation(message, state, repo)


@router.message(BookingStates.entering_phone)
async def on_phone_entered(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """Validate the typed phone and show the confirmation card (task #36).

    Manual text input is kept as an alternative to the "Поделиться
    контактом" button (task #55): the number goes through the same
    ``validate_phone`` normalization.
    """
    phone = validate_phone(message.text or "")
    if phone is None:
        await message.answer(
            "Телефон некорректен. Введите номер в формате +79991234567:"
        )
        return

    await state.update_data(phone=phone)
    await _redisplay_confirmation(message, state, repo)


@router.callback_query(
    BookingStates.confirming, F.data == "confirm:yes"
)
async def on_confirm_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository, bot
) -> None:
    """Save the confirmed booking, notify the user and the admin chat."""
    data = await state.get_data()
    service = repo.get_service(data["service_id"])
    master_id = data.get("master_id")
    booking = Booking(
        service_id=service.id,
        service_title=service.title,
        price=service.price,
        date=data["date"],
        time=data["time"],
        name=data["name"],
        phone=data["phone"],
        user_id=callback.from_user.id if callback.from_user else None,
        status="confirmed",
        master_id=master_id,
    )
    repo.save_booking(booking)
    await state.clear()

    details = _booking_details(
        service, booking.date, booking.time, booking.name, booking.phone,
        master_name=repo.get_master_name(master_id),
    )
    await callback.message.edit_text(f"Готово! Запись подтверждена:\n{details}")
    await callback.answer("Запись подтверждена")

    admin_chat_id = _admin_chat_id()
    if admin_chat_id:
        try:
            chat_id: int | str = int(admin_chat_id)
        except ValueError:
            chat_id = admin_chat_id
        await SendMessage(
            chat_id=chat_id,
            text=f"🆕 Новая запись!\n{details}\nСтатус: confirmed",
        ).as_(bot)


@router.callback_query(
    BookingStates.confirming, F.data == "confirm:cancel"
)
async def on_cancel_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    """Reset the dialog state and inform the user the booking was dropped."""
    await state.clear()
    await callback.message.edit_text(
        "Запись отменена. Начните заново командой /book, если захотите записаться."
    )
    await callback.answer("Отменено")


# -- "Отмена" (cancel) of the contact input steps, task #40 --------------------


@router.callback_query(
    StateFilter(BookingStates.entering_name, BookingStates.entering_phone),
    F.data == CANCEL_INPUT,
)
async def on_cancel_input(callback: CallbackQuery, state: FSMContext) -> None:
    """"Отмена" button on the name/phone input steps: reset the FSM state.

    The whole booking dialog is dropped (``state.clear()``) and the user is
    told how to start over (task #40).
    """
    await state.clear()
    await callback.message.edit_text(
        "Ввод отменён. Начните заново командой /book, если захотите записаться."
    )
    await callback.answer("Отменено")


# -- Cancel of a saved booking from the bookings list, task #45 ----------------


@router.callback_query(F.data.startswith(CANCEL_BOOKING_PREFIX))
async def on_cancel_booking(callback: CallbackQuery, repo: BookingRepository) -> None:
    """"Отменить" button on a booking: cancel it through the repository.

    The booking id is taken from the callback data
    (``cancel_booking:<booking_id>``) and passed to
    ``repo.cancel_booking`` together with the caller's user id, so the
    status is only changed for the user's own active booking. The user is
    notified of the result in either case (task #45). Works from any FSM
    state, like the /my_bookings command whose list the buttons belong to.
    """
    raw_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id if callback.from_user else None
    try:
        booking_id: int | None = int(raw_id)
    except ValueError:
        booking_id = None

    cancelled = (
        booking_id is not None
        and user_id is not None
        and repo.cancel_booking(booking_id, user_id)
    )
    if cancelled:
        await callback.message.edit_text("Запись отменена.")
        await callback.answer("Запись отменена")
    else:
        await callback.answer(
            "Запись не найдена или уже неактивна", show_alert=True
        )


# -- "Назад" (back) navigation, task #38 ---------------------------------------

#: FSM data keys owned by each step; they are dropped when the dialog rolls
#: back to the given step so no stale answers survive the rollback.
_ROLLBACK_DATA_KEYS = {
    BookingStates.choosing_service: (
        "service_id",
        "master_id",
        "date",
        "time",
        "name",
        "phone",
    ),
    BookingStates.choosing_master: ("master_id", "date", "time", "name", "phone"),
    BookingStates.choosing_date: ("date", "time", "name", "phone"),
    BookingStates.choosing_time: ("time", "name", "phone"),
    BookingStates.entering_name: ("name", "phone"),
    BookingStates.entering_phone: ("phone",),
}


async def _rollback_data(state: FSMContext, target: State) -> None:
    """Drop from the FSM data every key owned by ``target``'s step onward."""
    data = await state.get_data()
    for key in _ROLLBACK_DATA_KEYS.get(target, ()):
        data.pop(key, None)
    await state.set_data(data)


def _services_step(repo: BookingRepository):
    """Prompt text and inline keyboard of the first (services) step."""
    return "Выберите услугу:", build_services_keyboard(repo)


def _dates_step(repo: BookingRepository, master_id: str | None):
    """Prompt text and inline keyboard of the dates step (task #58).

    The step is rendered as the inline calendar of the master's bookable
    working dates; ``master_id`` is taken from the FSM data (it survives
    every rollback down to the dates step).
    """
    return "Выберите дату:", calendar_keyboard(
        repo, master_id or "", today=_today()
    )


def _time_step(repo: BookingRepository, date: str):
    """Prompt text and inline keyboard of the time-slot step for ``date``."""
    return (
        f"Дата: {date}\nВыберите свободное время:",
        build_slots_keyboard(repo, date),
    )


@router.callback_query(
    StateFilter(BookingStates.choosing_date, BookingStates.choosing_master),
    F.data == BACK_TO_SERVICES,
)
async def on_back_to_services(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" button on the dates or master step: roll back to services.

    The FSM state returns to ``choosing_service``, the data collected on the
    way back (including the picked master, task #57) is dropped and the
    services prompt with its keyboard is resent (task #38).
    """
    await _rollback_data(state, BookingStates.choosing_service)
    await state.set_state(BookingStates.choosing_service)
    text, keyboard = _services_step(repo)
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer("Возврат к выбору услуги")


@router.callback_query(BookingStates.choosing_time, F.data == BACK_TO_DATES)
async def on_back_to_dates(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" button on the time step: roll the FSM back to the dates.

    The FSM state returns to ``choosing_date``, the picked date/time are
    dropped (the chosen service is kept) and the dates keyboard is resent
    (task #38).
    """
    await _rollback_data(state, BookingStates.choosing_date)
    await state.set_state(BookingStates.choosing_date)
    data = await state.get_data()
    text, keyboard = _dates_step(repo, data.get("master_id"))
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer("Возврат к выбору даты")


@router.message(Command("back"))
async def cmd_back(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """/back — the "Назад" command: roll the dialog one FSM step back.

    Works from every state of the booking flow except the first one:
    confirming -> entering_phone -> entering_name -> choosing_time
    -> choosing_date -> choosing_service. The master selection step of
    task #57 rolls back to the services list as well: the master is tied
    to the service, so re-picking the service re-opens the master choice.
    The prompt text and the keyboard (or the input request) of the step
    being returned to are resent.
    """
    current = await state.get_state()

    if current is None:
        await message.answer(
            "Сейчас нет активного диалога. Начать запись можно командой /book."
        )
        return
    if current in MasterStates.__all_states__:
        # task #56: /back belongs to the booking flow; the schedule dialog
        # is navigated with its own "Назад" buttons and closed with /start
        await message.answer(
            "Сейчас открыто управление расписанием мастера. "
            "Листайтесь кнопками «Назад» на клавиатуре, завершить — /start."
        )
        return
    if current == BookingStates.choosing_service:
        await message.answer(
            "Уже первый шаг оформления. Начать заново можно командой /book."
        )
        return

    data = await state.get_data()
    if current == BookingStates.choosing_master:
        # task #57: the master step rolls back to the services list
        await _rollback_data(state, BookingStates.choosing_service)
        await state.set_state(BookingStates.choosing_service)
        text, keyboard = _services_step(repo)
    elif current == BookingStates.choosing_date:
        await _rollback_data(state, BookingStates.choosing_service)
        await state.set_state(BookingStates.choosing_service)
        text, keyboard = _services_step(repo)
    elif current == BookingStates.choosing_time:
        await _rollback_data(state, BookingStates.choosing_date)
        await state.set_state(BookingStates.choosing_date)
        # task #58: the dates step comes back as the master's calendar
        text, keyboard = _dates_step(repo, data.get("master_id"))
    elif current == BookingStates.entering_name:
        await _rollback_data(state, BookingStates.choosing_time)
        await state.set_state(BookingStates.choosing_time)
        text, keyboard = _time_step(repo, data["date"])
    elif current == BookingStates.entering_phone:
        await _rollback_data(state, BookingStates.entering_name)
        await state.set_state(BookingStates.entering_name)
        text, keyboard = "Укажите ваше имя:", cancel_keyboard()
    elif current == BookingStates.choosing_edit_field:
        # task #48: the field menu closes and the card is shown again
        await _redisplay_confirmation(message, state, repo)
        return
    else:  # BookingStates.confirming
        await _rollback_data(state, BookingStates.entering_phone)
        await state.set_state(BookingStates.entering_phone)
        # task #55: the phone step is re-rendered with the
        # "Поделиться контактом" reply keyboard as well
        await _ask_phone_with_keyboard(message)
        return

    if keyboard is None:
        await message.answer(text)
    else:
        await message.answer(text, reply_markup=keyboard)


# -- Field editing from the confirmation card, task #42 ------------------------

#: Mapping of the "edit:" callback field name to the FSM substate that
#: re-opens the corresponding input step (task #42).
_EDIT_TARGET_STATES = {
    "service": BookingStates.editing_service,
    "date": BookingStates.editing_date,
    "time": BookingStates.editing_time,
    "name": BookingStates.editing_name,
    "phone": BookingStates.editing_phone,
}


@router.callback_query(BookingStates.confirming, F.data == EDIT_MENU)
async def on_open_edit_menu(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Изменить" button on the confirmation card: open the field menu (task #48).

    The per-field edit buttons are hidden until this press: the dialog
    moves to the ``choosing_edit_field`` state and the field selection
    keyboard (one button per editable parameter plus "Назад") is shown.
    No booking data is touched.
    """
    await state.set_state(BookingStates.choosing_edit_field)
    await callback.message.edit_text(
        "Какое поле изменить?", reply_markup=edit_field_keyboard()
    )
    await callback.answer("Выберите поле")


@router.callback_query(
    BookingStates.choosing_edit_field, F.data == BACK_TO_CONFIRM
)
async def on_back_from_edit_menu(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" on the field selection menu: back to the card (task #48).

    The menu is closed without editing anything: the FSM returns to
    ``confirming`` and the card with all its data is re-shown.
    """
    await _redisplay_confirmation(callback.message, state, repo)
    await callback.answer("Возврат к подтверждению")


@router.callback_query(
    BookingStates.choosing_edit_field, F.data.startswith(EDIT_FIELD_PREFIX)
)
async def on_edit_field(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Field pressed on the selection menu: re-open that field (task #42, #48).

    Reachable only from the ``choosing_edit_field`` state, i.e. only after
    the "Изменить" press (task #48). The dialog rolls back to the input
    step of the chosen parameter only: all previously collected booking
    data stays in the FSM context (there is no data rollback here, unlike
    the "Назад" navigation of task #38), so returning to the confirmation
    card loses nothing.
    """
    field = callback.data.split(":", 1)[1]
    if field == "menu":
        # a stale "Изменить" press inside the menu itself: stay on the menu
        await callback.answer()
        return
    target = _EDIT_TARGET_STATES.get(field)
    if target is None:
        await callback.answer("Неизвестное поле", show_alert=True)
        return

    data = await state.get_data()
    if field == "service":
        text, keyboard = "Выберите услугу:", build_services_keyboard(repo)
    elif field == "date":
        # task #42 editing flow keeps the plain dates list keyboard; the
        # inline calendar of task #58 drives the main choosing_date step
        text, keyboard = "Выберите дату:", build_dates_keyboard(repo)
    elif field == "time":
        text = f"Дата: {data['date']}\nВыберите свободное время:"
        keyboard = build_slots_keyboard(repo, data["date"])
    elif field == "name":
        text, keyboard = "Укажите новое имя:", None
    else:  # field == "phone"
        text, keyboard = (
            "Укажите новый телефон в формате +79991234567:",
            None,
        )

    await state.set_state(target)
    if keyboard is None:
        await callback.message.edit_text(text)
    else:
        await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer("Выберите новое значение")


@router.callback_query(
    BookingStates.editing_service, F.data.startswith("service:")
)
async def on_service_chosen_edit(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """New service chosen while editing: re-pick a master for it (task #57).

    A booking master must provide its service, so the previously picked
    master is dropped and the master selection of the new service opens.
    Once a master is picked there, :func:`on_booking_master_chosen` notices
    that every other field is already collected and returns the dialog to
    the confirmation card (task #42: nothing is lost on the way back).
    """
    service_id = callback.data.split(":", 1)[1]
    service = repo.get_service(service_id)
    if service is None:
        await callback.answer("Такой услуги нет", show_alert=True)
        return
    if not repo.get_masters_by_service(service.id):
        await callback.answer(
            "Для этой услуги пока нет мастеров", show_alert=True
        )
        return
    await state.update_data(service_id=service.id, master_id=None)
    await state.set_state(BookingStates.choosing_master)
    await callback.message.edit_text(
        f"Услуга: {_service_line(service)}\nВыберите мастера:",
        reply_markup=build_service_masters_keyboard(repo, service.id),
    )
    await callback.answer("Услуга обновлена, выберите мастера")


@router.callback_query(
    BookingStates.editing_date, F.data.startswith("dates_page:")
)
async def on_dates_page_edit(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Pagination of the dates keyboard while editing the date (task #42)."""
    page = int(callback.data.split(":", 1)[1])
    await callback.message.edit_text(
        "Выберите дату:", reply_markup=build_dates_keyboard(repo, page=page)
    )
    await callback.answer()


@router.callback_query(
    BookingStates.editing_date, F.data.startswith("date:")
)
async def on_date_chosen_edit(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """New date chosen while editing: save it and re-show the card.

    The other fields (including the time) are kept in the context; the
    client may edit the time separately if the old slot does not fit.
    """
    date = callback.data.split(":", 1)[1]
    await state.update_data(date=date)
    await _redisplay_confirmation(callback.message, state, repo)
    await callback.answer("Дата обновлена")


@router.callback_query(
    BookingStates.editing_time, F.data.startswith("time:")
)
async def on_time_chosen_edit(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """New time slot chosen while editing: save it and re-show the card."""
    time_slot = callback.data.split(":", 1)[1]
    await state.update_data(time=time_slot)
    await _redisplay_confirmation(callback.message, state, repo)
    await callback.answer("Время обновлено")


@router.message(BookingStates.editing_name)
async def on_name_edited(message: Message, state: FSMContext, repo: BookingRepository) -> None:
    """New name entered while editing: validate, save and re-show the card.

    An invalid name re-asks without touching the stored data (task #42).
    """
    name = validate_name(message.text or "")
    if name is None:
        await message.answer(
            "Имя некорректно. Введите имя буквами, "
            "от 2 до 64 символов (без цифр):"
        )
        return
    await state.update_data(name=name)
    await _redisplay_confirmation(message, state, repo)


@router.message(BookingStates.editing_phone)
async def on_phone_edited(message: Message, state: FSMContext, repo: BookingRepository) -> None:
    """New phone entered while editing: validate, save and re-show the card.

    An invalid phone re-asks without touching the stored data (task #42).
    """
    phone = validate_phone(message.text or "")
    if phone is None:
        await message.answer(
            "Телефон некорректен. Введите номер в формате +79991234567:"
        )
        return
    await state.update_data(phone=phone)
    await _redisplay_confirmation(message, state, repo)


@router.callback_query(
    StateFilter(BookingStates.editing_date, BookingStates.editing_time),
    F.data.in_([BACK_TO_SERVICES, BACK_TO_DATES]),
)
async def on_back_from_edit(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" pressed while editing date/time: back to the card (task #42).

    The date/time keyboards carry the "Назад" buttons of the original
    steps; in edit mode they simply return to the confirmation card
    without dropping any data.
    """
    await _redisplay_confirmation(callback.message, state, repo)
    await callback.answer("Возврат к подтверждению")


# -- Fallback for messages outside an active FSM state, task #43 ---------------


@router.message(StateFilter(None))
async def on_fallback_message(message: Message) -> None:
    """Fallback: any text received while no FSM state is active (task #43).

    Registered last, so it only catches messages that matched no other
    handler and whose FSM state is ``None``: arbitrary chat text or an
    unknown command. The user gets a hint pointing at /help; the FSM
    context is left untouched.
    """
    text = (message.text or "").strip()
    if text.startswith("/"):
        await message.answer(
            "Неизвестная команда. Список доступных команд: /help"
        )
    else:
        await message.answer(
            "Не понял это сообщение.\n"
            "Начать запись можно командой /book, "
            "список команд — /help."
        )


# -- Master schedule management, task #56 ----------------------------------------

#: Pattern of a working date typed by the user: ``YYYY-MM-DD``.
_MASTER_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: Pattern of a time slot typed by the user: ``HH:MM`` (24-hour clock).
_MASTER_TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def validate_master_date(raw: str) -> str | None:
    """Return the date as ``YYYY-MM-DD`` or None when it is not a real date."""
    text = (raw or "").strip()
    if not _MASTER_DATE_PATTERN.match(text):
        return None
    try:
        _date.fromisoformat(text)
    except ValueError:
        return None
    return text


def validate_master_time(raw: str) -> str | None:
    """Return the slot as zero-padded ``HH:MM`` or None when invalid."""
    match = _MASTER_TIME_PATTERN.match((raw or "").strip())
    if match is None:
        return None
    return f"{int(match.group(1)):02d}:{match.group(2)}"


async def _show_master_dates(
    callback: CallbackQuery, repo: BookingRepository, master_id: str
) -> None:
    """Render the working dates view of the master (task #56)."""
    master = repo.get_master(master_id)
    await callback.message.edit_text(
        f"Расписание мастера {master.name if master else master_id}:\n"
        "Выберите дату или добавьте новую:",
        reply_markup=build_master_dates_keyboard(repo, master_id),
    )


@router.message(Command("schedule", "masters"))
async def cmd_schedule(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """/schedule: start the master schedule management dialog (task #56).

    The dialog is entered through the ``choosing_master`` state: the list
    of registered masters is shown, and picking one opens his working
    dates (managed further with callbacks). The ``/masters`` spelling is
    kept as an alias.
    """
    await state.set_state(MasterStates.choosing_master)
    await message.answer(
        "Выберите мастера:", reply_markup=build_masters_keyboard(repo)
    )


@router.callback_query(
    MasterStates.choosing_master, F.data.startswith(MASTER_PREFIX)
)
async def on_master_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Master pressed on the selection keyboard: show his schedule (task #56).

    The master id is kept in the FSM context (``schedule_master_id``) so
    the date/slot callbacks know whose schedule is being managed; an
    unknown master id is rejected with an alert.
    """
    master_id = callback.data.split(":", 1)[1]
    if repo.get_master(master_id) is None:
        await callback.answer("Такого мастера нет", show_alert=True)
        return
    await state.update_data(schedule_master_id=master_id)
    await _show_master_dates(callback, repo, master_id)
    await callback.answer("Выберите дату")


@router.callback_query(
    MasterStates.choosing_master, F.data == MSCHED_ADD_DATE
)
async def on_add_master_date(callback: CallbackQuery, state: FSMContext) -> None:
    """"Добавить дату": ask for a working date of the master (task #56).

    The dialog moves to ``entering_date`` where the typed date is
    validated and stored into the master's schedule.
    """
    await state.set_state(MasterStates.entering_date)
    await callback.message.edit_text(
        "Введите рабочую дату мастера в формате ГГГГ-ММ-ДД "
        "(например, 2026-02-01):"
    )
    await callback.answer()


@router.message(MasterStates.entering_date)
async def on_master_date_entered(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """Working date typed by the user: validate it and ask for the first slot.

    The date is stored in the master's schedule through
    ``repo.add_master_date``; an invalid or already existing date re-asks
    without touching the stored schedule (task #56).
    """
    data = await state.get_data()
    master_id = data.get("schedule_master_id", "")
    date = validate_master_date(message.text or "")
    if date is None:
        await message.answer(
            "Дата некорректна. Введите дату в формате ГГГГ-ММ-ДД "
            "(например, 2026-02-01):"
        )
        return
    if not repo.add_master_date(master_id, date):
        await message.answer(
            "Такая дата у мастера уже есть или мастер неизвестен. "
            "Введите новую дату в формате ГГГГ-ММ-ДД:"
        )
        return
    await state.update_data(schedule_date=date)
    await state.set_state(MasterStates.entering_time)
    await message.answer(
        f"Дата {date} добавлена.\n"
        "Введите время первого слота в формате ЧЧ:ММ (например, 10:00):"
    )


@router.message(MasterStates.entering_time)
async def on_master_time_entered(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """Time slot typed by the user: save it and show the updated dates view.

    The slot goes into the master's schedule through ``repo.add_master_slot``
    for the date collected on the previous step; an invalid or duplicated
    time re-asks (task #56). On success the dialog returns to the dates
    view of the same master.
    """
    data = await state.get_data()
    master_id = data.get("schedule_master_id", "")
    date = data.get("schedule_date", "")
    time_slot = validate_master_time(message.text or "")
    if time_slot is None:
        await message.answer(
            "Время некорректно. Введите время в формате ЧЧ:ММ (например, 10:00):"
        )
        return
    if not repo.add_master_slot(master_id, date, time_slot):
        await message.answer(
            "Такой слот уже есть в расписании. "
            "Введите другое время в формате ЧЧ:ММ:"
        )
        return

    await state.set_state(MasterStates.choosing_master)
    await message.answer(
        f"Слот {time_slot} для {date} добавлен.",
        reply_markup=build_master_dates_keyboard(repo, master_id),
    )


@router.callback_query(
    MasterStates.choosing_master, F.data.startswith(MSCHED_DATE_PREFIX)
)
async def on_master_date_view(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Date pressed on the dates view: show its slots with delete buttons.

    Every stored slot is offered with its ``msched:delslot:<date>:<time>``
    button; the "Добавить слот" button of the same keyboard asks for a new
    time of this date (task #56).
    """
    date = callback.data[len(MSCHED_DATE_PREFIX):]
    data = await state.get_data()
    master_id = data.get("schedule_master_id")
    if master_id is None or repo.get_master(master_id) is None:
        await callback.answer("Сначала выберите мастера", show_alert=True)
        return
    await callback.message.edit_text(
        f"Слоты на {date} (нажмите на слот, чтобы удалить):",
        reply_markup=build_master_date_keyboard(repo, master_id, date),
    )
    await callback.answer()


@router.callback_query(
    MasterStates.choosing_master, F.data.startswith(MSCHED_ADD_SLOT_PREFIX)
)
async def on_add_master_slot(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Добавить слот" on the slots view: ask for a new time of the date.

    The date is taken from the callback data and remembered in the FSM
    context, then the dialog moves to ``entering_time`` (task #56).
    """
    date = callback.data[len(MSCHED_ADD_SLOT_PREFIX):]
    data = await state.get_data()
    master_id = data.get("schedule_master_id")
    if master_id is None or repo.get_master(master_id) is None:
        await callback.answer("Сначала выберите мастера", show_alert=True)
        return
    await state.update_data(schedule_date=date)
    await state.set_state(MasterStates.entering_time)
    await callback.message.edit_text(
        f"Введите время слота для {date} в формате ЧЧ:ММ (например, 10:00):"
    )
    await callback.answer()


@router.callback_query(
    MasterStates.choosing_master, F.data.startswith(MSCHED_DEL_SLOT_PREFIX)
)
async def on_delete_master_slot(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Slot delete button: remove the slot and re-render the slots view.

    The callback data is ``msched:delslot:<date>:<time>``; the removal goes
    through ``repo.remove_master_slot`` and the slots view of the same date
    is shown again with the remaining slots (task #56).
    """
    rest = callback.data[len(MSCHED_DEL_SLOT_PREFIX):]
    date, _, time_slot = rest.partition(":")
    data = await state.get_data()
    master_id = data.get("schedule_master_id")
    removed = (
        master_id is not None
        and repo.remove_master_slot(master_id, date, time_slot)
    )
    if not removed:
        await callback.answer("Слот не найден", show_alert=True)
        return
    if repo.get_master_slots(master_id, date):
        # the date still has slots: stay on the slots view
        await callback.message.edit_text(
            f"Слоты на {date} (нажмите на слот, чтобы удалить):",
            reply_markup=build_master_date_keyboard(repo, master_id, date),
        )
    else:
        # the date became empty: fall back to the dates view
        await _show_master_dates(callback, repo, master_id)
    await callback.answer("Слот удалён")


@router.callback_query(
    MasterStates.choosing_master, F.data == MSCHED_BACK_TO_DATES
)
async def on_master_back_to_dates(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" on the slots view: back to the master dates view (task #56)."""
    data = await state.get_data()
    master_id = data.get("schedule_master_id")
    if master_id is None or repo.get_master(master_id) is None:
        await callback.answer("Сначала выберите мастера", show_alert=True)
        return
    await _show_master_dates(callback, repo, master_id)
    await callback.answer("Возврат к датам")


@router.callback_query(
    MasterStates.choosing_master, F.data == MSCHED_BACK_TO_MASTERS
)
async def on_master_back_to_masters(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """"Назад" on the dates view: back to the master selection (task #56).

    The managed master is forgotten; picking another master (or the same
    one again) restarts the schedule dialog from the selection keyboard.
    """
    await state.update_data(schedule_master_id=None, schedule_date=None)
    await callback.message.edit_text(
        "Выберите мастера:", reply_markup=build_masters_keyboard(repo)
    )
    await callback.answer("Возврат к мастерам")
