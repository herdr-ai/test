"""Tests for task #47: repo.count_user_bookings and the /help command.

The /help answer must list the commands (task #43), describe the booking
scenario and show the number of the user's active bookings, without
changing the /my_bookings contract.
"""

from bot.handlers import (
    HELP_SCENARIO_TEXT,
    HELP_TEXT,
    build_help_text,
    cmd_help,
    on_reply_help,
    router,
)
from bot.keyboards import REPLY_HELP_TEXT
from bot.repository import Booking, BookingRepository, build_default_repository
from bot.states import BookingStates
from tests.conftest import current_state, make_message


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
    """A booking with sensible defaults (overridable per test)."""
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


class TestCountUserBookings:
    """Repository side: repo.count_user_bookings(user_id) (task #47, ET 1)."""

    def test_zero_on_fresh_repository(self):
        assert BookingRepository().count_user_bookings(42) == 0

    def test_counts_only_own_bookings(self):
        repo = BookingRepository()
        repo.save_booking(_booking(user_id=42))
        repo.save_booking(_booking(user_id=42))
        repo.save_booking(_booking(user_id=7))

        assert repo.count_user_bookings(42) == 2
        assert repo.count_user_bookings(7) == 1

    def test_counts_only_active_bookings(self):
        repo = BookingRepository()
        repo.save_booking(_booking(date="2026-01-10"))
        repo.save_booking(_booking(date="2026-01-11", status="pending"))

        assert repo.count_user_bookings(42) == 1

    def test_cancelled_booking_is_not_counted(self):
        repo = BookingRepository()
        booking_id = repo.save_booking(_booking())
        repo.cancel_booking(booking_id, 42)

        assert repo.count_user_bookings(42) == 0

    def test_count_matches_get_user_bookings(self):
        repo = BookingRepository()
        for booking in (
            _booking(date="2026-01-10"),
            _booking(date="2026-01-11"),
            _booking(user_id=7),
            _booking(status="pending"),
        ):
            repo.save_booking(booking)

        assert repo.count_user_bookings(42) == len(repo.get_user_bookings(42))

    def test_default_repository_has_no_bookings(self):
        assert build_default_repository().count_user_bookings(42) == 0


class TestHelpCommand:
    """Handler side: /help with commands, scenario and bookings count."""

    async def test_help_lists_all_commands(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        text = bot.last_text()
        for command in ("/start", "/book", "/my_bookings", "/back", "/help"):
            assert command in text

    async def test_help_describes_the_booking_scenario(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        text = bot.last_text()
        assert HELP_SCENARIO_TEXT in text
        assert "/book" in text and "/my_bookings" in text

    async def test_help_shows_zero_bookings_for_new_user(self, bot, state, repo):
        message = make_message("/help", bot, user_id=42)

        await cmd_help(message=message, repo=repo)

        assert "Активных броней: 0" in bot.last_text()

    async def test_help_shows_the_users_active_bookings_count(self, bot, state, repo):
        repo.save_booking(_booking(user_id=42))
        repo.save_booking(_booking(user_id=42, date="2026-01-11"))
        repo.save_booking(_booking(user_id=7))
        message = make_message("/help", bot, user_id=42)

        await cmd_help(message=message, repo=repo)

        assert "Активных броней: 2" in bot.last_text()

    async def test_help_sends_exactly_one_message(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert len(bot.sent_messages()) == 1
        assert bot.last_text() == build_help_text(0)

    async def test_help_does_not_touch_fsm_state(self, bot, state, repo):
        # An unfinished booking must survive the help request.
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10")
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert await current_state(state) == BookingStates.entering_name
        assert await state.get_data() == {"service_id": "haircut", "date": "2026-01-10"}

    async def test_help_works_without_previous_state(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert await current_state(state) is None
        assert HELP_TEXT in bot.last_text()

    async def test_help_handler_is_registered_on_the_router(self):
        from aiogram.filters.command import Command

        registered = False
        for handler in router.message.handlers:
            if handler.callback is not cmd_help:
                continue
            filters = handler.filters
            filter_list = filters if isinstance(filters, list) else [filters]
            for filter_object in filter_list:
                command_filter = getattr(filter_object, "callback", None)
                if isinstance(command_filter, Command):
                    assert "help" in command_filter.commands
                    registered = True
        assert registered, "cmd_help is not registered on the router"


class TestHelpReplyButton:
    """The "Помощь" Reply button shows the same /help answer (task #46)."""

    async def test_help_button_shows_commands_and_count(self, bot, state, repo):
        repo.save_booking(_booking(user_id=42))
        message = make_message(REPLY_HELP_TEXT, bot, user_id=42)

        await on_reply_help(message=message, repo=repo)

        text = bot.last_text()
        assert "/my_bookings" in text
        assert "Активных броней: 1" in text
        assert len(bot.sent_messages()) == 1


class TestMyBookingsContractUnchanged:
    """AC: the /my_bookings output is not altered by task #47."""

    async def test_my_bookings_output_has_no_count_line(self, bot, state, repo):
        from bot.handlers import cmd_my_bookings

        repo.save_booking(_booking(user_id=42))
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        text = bot.last_text()
        assert "Активных броней" not in text
        assert "Стрижка" in text