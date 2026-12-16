"""Command and callback handlers implementing the booking FSM dialog."""

import os

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.methods import SendMessage
from aiogram.types import CallbackQuery, Message

from bot.keyboards import (
    build_dates_keyboard,
    build_services_keyboard,
    confirm_keyboard,
    slots_keyboard,
)
from bot.repository import Booking, BookingRepository
from bot.states import BookingStates
from bot.validation import validate_name, validate_phone

router = Router(name="booking")


def _service_line(service) -> str:
    return f"{service.title} — {service.price} ₽"


def _booking_details(service, date: str, time: str, name: str, phone: str) -> str:
    """Shared textual details of a booking (card, user and admin messages)."""
    return (
        f"Услуга: {_service_line(service)}\n"
        f"Дата: {date}\n"
        f"Время: {time}\n"
        f"Имя: {name}\n"
        f"Телефон: {phone}"
    )


def _admin_chat_id() -> str:
    """Chat id of the administrator chat (empty string if not configured)."""
    return os.environ.get("ADMIN_CHAT_ID", "").strip()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    """/start: reset any unfinished dialog and greet the user."""
    await state.clear()
    await message.answer(
        "Здравствуйте! Я бот записи в барбершоп.\n"
        "Отправьте /book, чтобы записаться на визит."
    )


@router.message(Command("book"))
async def cmd_book(message: Message, state: FSMContext, repo: BookingRepository) -> None:
    """/book: start the booking flow with the services list."""
    await state.set_state(BookingStates.choosing_service)
    await message.answer(
        "Выберите услугу:", reply_markup=build_services_keyboard(repo)
    )


@router.callback_query(
    BookingStates.choosing_service, F.data.startswith("service:")
)
async def on_service_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Save the chosen service into FSM context and ask for a date."""
    service_id = callback.data.split(":", 1)[1]
    service = repo.get_service(service_id)
    if service is None:
        await callback.answer("Такой услуги нет", show_alert=True)
        return
    await state.update_data(service_id=service.id)
    await state.set_state(BookingStates.choosing_date)
    await callback.message.edit_text(
        f"Услуга: {_service_line(service)}\nВыберите дату:",
        reply_markup=build_dates_keyboard(repo),
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_date, F.data.startswith("dates_page:")
)
async def on_dates_page(callback: CallbackQuery, repo: BookingRepository) -> None:
    """Pagination of the dates keyboard."""
    page = int(callback.data.split(":", 1)[1])
    await callback.message.edit_text(
        "Выберите дату:", reply_markup=build_dates_keyboard(repo, page=page)
    )
    await callback.answer()


@router.callback_query(
    BookingStates.choosing_date, F.data.startswith("date:")
)
async def on_date_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository
) -> None:
    """Fetch free slots for the date from the repository and show them."""
    date = callback.data.split(":", 1)[1]
    slots = repo.get_slots(date)
    if not slots:
        await callback.answer("На эту дату нет свободных слотов", show_alert=True)
        return
    await state.update_data(date=date)
    await state.set_state(BookingStates.choosing_time)
    await callback.message.edit_text(
        f"Дата: {date}\nВыберите свободное время:",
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
    await callback.message.edit_text("Укажите ваше имя:")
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
    await message.answer("Укажите ваш телефон в формате +79991234567:")


@router.message(BookingStates.entering_phone)
async def on_phone_entered(
    message: Message, state: FSMContext, repo: BookingRepository
) -> None:
    """Validate the phone and show the confirmation card (task #36)."""
    phone = validate_phone(message.text or "")
    if phone is None:
        await message.answer(
            "Телефон некорректен. Введите номер в формате +79991234567:"
        )
        return

    await state.update_data(phone=phone)
    data = await state.get_data()
    service = repo.get_service(data["service_id"])
    details = _booking_details(
        service, data["date"], data["time"], data["name"], phone
    )
    await state.set_state(BookingStates.confirming)
    await message.answer(
        f"Проверьте данные записи:\n{details}",
        reply_markup=confirm_keyboard(),
    )


@router.callback_query(
    BookingStates.confirming, F.data == "confirm:yes"
)
async def on_confirm_chosen(
    callback: CallbackQuery, state: FSMContext, repo: BookingRepository, bot
) -> None:
    """Save the confirmed booking, notify the user and the admin chat."""
    data = await state.get_data()
    service = repo.get_service(data["service_id"])
    booking = Booking(
        service_id=service.id,
        service_title=service.title,
        price=service.price,
        date=data["date"],
        time=data["time"],
        name=data["name"],
        phone=data["phone"],
        status="confirmed",
    )
    repo.save_booking(booking)
    await state.clear()

    details = _booking_details(
        service, booking.date, booking.time, booking.name, booking.phone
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
