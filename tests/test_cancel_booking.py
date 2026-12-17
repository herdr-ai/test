"""Tests for task #45: cancelling a saved booking.

Covers: the ``cancel_booking`` repository method (status change only on
matching ``booking_id`` + ``user_id`` and an active status), the cancel
buttons keyboard and the cancel-booking callback handler (successful and
unsuccessful cancellation, plus router registration).
"""

from aiogram.methods import AnswerCallbackQuery, EditMessageText
from aiogram.types import InlineKeyboardMarkup

from bot.handlers import cmd_my_bookings, on_cancel_booking
from bot.keyboards import CANCEL_BOOKING_PREFIX, cancel_bookings_keyboard
from bot.repository import Booking, BookingRepository
from tests.conftest import make_callback, make_message


def _booking(
    service_title: str = "Стрижка",
    price: int = 1500,
    date: str = "2026-01-10",
    time: str = "10:00",
    name: str = "Иван",
    phone: str = "+79991234567",
    user_id: int = 42,
    status: str = "confirmed",
) -> Booking:
    """A booking record with sensible defaults (overridable per test)."""
    return Booking(
        service_id="haircut",
        service_title=service_title,
        price=price,
        date=date,
        time=time,
        name=name,
        phone=phone,
        user_id=user_id,
        status=status,
    )


def _saved(repo: BookingRepository, **kwargs) -> Booking:
    """Save a booking through the repository and return the stored record."""
    repo.save_booking(_booking(**kwargs))
    return repo.get_bookings()[-1]


class TestSaveBookingIds:
    """The repository assigns every saved booking an id (task #45)."""

    def test_save_booking_returns_and_stores_the_id(self):
        repo = BookingRepository()
        booking_id = repo.save_booking(_booking())

        stored = repo.get_bookings()[0]
        assert booking_id == stored.booking_id

    def test_ids_are_unique_per_booking(self):
        repo = BookingRepository()
        first = repo.save_booking(_booking(date="2026-01-10"))
        second = repo.save_booking(_booking(date="2026-01-11"))

        assert first != second


class TestCancelBooking:
    """Repository side: repo.cancel_booking(booking_id, user_id) (AC 1)."""

    def test_cancel_sets_the_cancelled_status(self):
        repo = BookingRepository()
        stored = _saved(repo)

        assert repo.cancel_booking(stored.booking_id, 42) is True
        assert repo.get_bookings()[0].status == "cancelled"

    def test_cancelled_booking_leaves_the_active_list(self):
        repo = BookingRepository()
        stored = _saved(repo)

        repo.cancel_booking(stored.booking_id, 42)

        assert repo.get_user_bookings(42) == []

    def test_cancel_requires_matching_user_id(self):
        repo = BookingRepository()
        stored = _saved(repo, user_id=42)

        assert repo.cancel_booking(stored.booking_id, 7) is False
        assert repo.get_bookings()[0].status == "confirmed"
        assert repo.get_user_bookings(42) == [repo.get_bookings()[0]]

    def test_cancel_requires_matching_booking_id(self):
        repo = BookingRepository()
        _saved(repo)

        assert repo.cancel_booking(9999, 42) is False
        assert repo.get_bookings()[0].status == "confirmed"

    def test_cancel_of_inactive_booking_fails(self):
        repo = BookingRepository()
        stored = _saved(repo, status="pending")

        assert repo.cancel_booking(stored.booking_id, 42) is False
        assert repo.get_bookings()[0].status == "pending"

    def test_cancel_touches_only_the_matching_booking(self):
        repo = BookingRepository()
        mine = _saved(repo, date="2026-01-10", user_id=42)
        other = _saved(repo, date="2026-01-11", user_id=7)

        repo.cancel_booking(mine.booking_id, 42)

        assert repo.get_bookings()[0].status == "cancelled"
        assert repo.get_bookings()[1].status == "confirmed"
        assert other.status == "confirmed"  # the old record is never mutated

    def test_second_cancel_of_the_same_booking_fails(self):
        repo = BookingRepository()
        stored = _saved(repo)

        assert repo.cancel_booking(stored.booking_id, 42) is True
        assert repo.cancel_booking(stored.booking_id, 42) is False
        assert repo.get_bookings()[0].status == "cancelled"

    def test_cancel_on_empty_repository_fails(self):
        assert BookingRepository().cancel_booking(1, 42) is False


class TestCancelBookingsKeyboard:
    """Keyboard side: cancel buttons with the booking id (AC 2)."""

    def test_returns_inline_keyboard_markup(self):
        repo = BookingRepository()
        stored = _saved(repo)

        assert isinstance(cancel_bookings_keyboard([stored]), InlineKeyboardMarkup)

    def test_one_button_per_booking(self):
        repo = BookingRepository()
        first = _saved(repo, date="2026-01-10")
        second = _saved(repo, date="2026-01-11", service_title="Бритьё бороды")

        kb = cancel_bookings_keyboard([first, second])

        assert len(kb.inline_keyboard) == 2

    def test_callback_data_carries_the_booking_id(self):
        repo = BookingRepository()
        first = _saved(repo, date="2026-01-10")
        second = _saved(repo, date="2026-01-11")

        kb = cancel_bookings_keyboard([first, second])

        callbacks = [
            btn.callback_data for row in kb.inline_keyboard for btn in row
        ]
        assert callbacks == [
            f"{CANCEL_BOOKING_PREFIX}{first.booking_id}",
            f"{CANCEL_BOOKING_PREFIX}{second.booking_id}",
        ]

    def test_button_text_names_the_booking(self):
        repo = BookingRepository()
        stored = _saved(repo, service_title="Окрашивание", date="2026-01-12", time="15:00")

        kb = cancel_bookings_keyboard([stored])

        text = kb.inline_keyboard[0][0].text
        assert "Окрашивание" in text
        assert "2026-01-12" in text
        assert "15:00" in text

    def test_empty_list_gives_empty_keyboard(self):
        assert cancel_bookings_keyboard([]).inline_keyboard == []

    def test_unsaved_bookings_are_skipped(self):
        unsaved = _booking()  # booking_id is None until the booking is saved
        assert cancel_bookings_keyboard([unsaved]).inline_keyboard == []


class TestCancelBookingHandler:
    """Handler side: the cancel-booking callback (AC 3)."""

    async def test_successful_cancel_updates_status_and_notifies(self, bot):
        repo = BookingRepository()
        stored = _saved(repo)
        callback = make_callback(
            f"{CANCEL_BOOKING_PREFIX}{stored.booking_id}",
            bot,
            make_message("(list)", bot),
        )

        await on_cancel_booking(callback=callback, repo=repo)

        assert repo.get_bookings()[0].status == "cancelled"
        edited = bot.edited_messages()[-1]
        assert isinstance(edited, EditMessageText)
        assert "отменена" in edited.text
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].text == "Запись отменена"

    async def test_other_users_booking_is_not_cancelled(self, bot):
        repo = BookingRepository()
        stored = _saved(repo, user_id=7)  # somebody else's booking
        callback = make_callback(  # pressed by user 42 (the default in conftest)
            f"{CANCEL_BOOKING_PREFIX}{stored.booking_id}",
            bot,
            make_message("(list)", bot),
        )

        await on_cancel_booking(callback=callback, repo=repo)

        assert repo.get_bookings()[0].status == "confirmed"
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True
        assert "не найдена" in answers[-1].text

    async def test_unknown_booking_id_is_rejected(self, bot):
        repo = BookingRepository()
        callback = make_callback(
            f"{CANCEL_BOOKING_PREFIX}9999", bot, make_message("(list)", bot)
        )

        await on_cancel_booking(callback=callback, repo=repo)

        assert repo.get_bookings() == []
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

    async def test_invalid_booking_id_in_callback_data_is_rejected(self, bot):
        repo = BookingRepository()
        callback = make_callback(
            f"{CANCEL_BOOKING_PREFIX}not-a-number", bot, make_message("(list)", bot)
        )

        await on_cancel_booking(callback=callback, repo=repo)

        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

    async def test_already_cancelled_booking_cannot_be_cancelled_again(self, bot):
        repo = BookingRepository()
        stored = _saved(repo)
        first = make_callback(
            f"{CANCEL_BOOKING_PREFIX}{stored.booking_id}",
            bot,
            make_message("(list)", bot),
        )
        second = make_callback(
            f"{CANCEL_BOOKING_PREFIX}{stored.booking_id}",
            bot,
            make_message("(list)", bot),
            query_id="q2",
        )

        await on_cancel_booking(callback=first, repo=repo)
        await on_cancel_booking(callback=second, repo=repo)

        assert repo.get_bookings()[0].status == "cancelled"
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert len(answers) == 2
        assert answers[0].text == "Запись отменена"
        assert answers[1].show_alert is True


class TestMyBookingsCancelButtons:
    """Task #45: the /my_bookings list offers the cancel buttons."""

    async def test_bookings_list_offers_cancel_buttons(self, bot):
        repo = BookingRepository()
        stored = _saved(repo)
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        sent = bot.sent_messages()[-1]
        assert sent.reply_markup is not None
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert f"{CANCEL_BOOKING_PREFIX}{stored.booking_id}" in callbacks

    async def test_no_keyboard_when_there_are_no_bookings(self, bot):
        repo = BookingRepository()
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        assert bot.sent_messages()[-1].reply_markup is None


class TestCancelBookingRegistration:
    """AC 3: the cancel handler is registered on the bot router."""

    def test_handler_is_registered_on_the_router(self):
        from bot.handlers import router

        registered = any(
            handler.callback is on_cancel_booking
            for handler in router.callback_query.handlers
        )
        assert registered, "on_cancel_booking is not registered on the router"
