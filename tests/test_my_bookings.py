"""Tests for task #44: get_user_bookings and the /my_bookings handler."""

from bot.handlers import cmd_my_bookings
from bot.repository import Booking, BookingRepository, build_default_repository
from tests.conftest import make_message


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
    """A confirmed booking with sensible defaults (overridable per test)."""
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


class TestGetUserBookings:
    """Repository side: repo.get_user_bookings(user_id) (task #44, AC 1)."""

    def test_returns_only_the_users_bookings(self):
        repo = BookingRepository()
        mine = _booking(user_id=42)
        other = _booking(user_id=7)
        repo.save_booking(mine)
        repo.save_booking(other)

        assert repo.get_user_bookings(42) == [mine]

    def test_empty_list_for_user_without_bookings(self):
        repo = BookingRepository()
        repo.save_booking(_booking(user_id=7))

        assert repo.get_user_bookings(42) == []

    def test_empty_list_on_fresh_repository(self):
        assert BookingRepository().get_user_bookings(42) == []

    def test_only_active_bookings_are_returned(self):
        repo = BookingRepository()
        active = _booking(date="2026-01-10")
        pending = _booking(date="2026-01-11", status="pending")
        repo.save_booking(active)
        repo.save_booking(pending)

        assert repo.get_user_bookings(42) == [active]

    def test_all_user_bookings_returned_in_insertion_order(self):
        repo = BookingRepository()
        first = _booking(date="2026-01-10", time="10:00")
        second = _booking(
            service_title="Бритьё бороды",
            price=800,
            date="2026-01-11",
            time="12:00",
        )
        repo.save_booking(first)
        repo.save_booking(second)

        assert repo.get_user_bookings(42) == [first, second]

    def test_default_repository_has_no_bookings(self):
        repo = build_default_repository()

        assert repo.get_user_bookings(42) == []


class TestMyBookingsCommand:
    """Handler side: the /my_bookings command (task #44, AC 2)."""

    async def test_empty_list_notifies_the_user(self, bot):
        repo = BookingRepository()
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        assert len(bot.sent_messages()) == 1
        text = bot.last_text()
        assert "нет" in text
        assert "/book" in text

    async def test_empty_list_on_default_repository(self, bot):
        repo = build_default_repository()
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        text = bot.last_text()
        assert "нет" in text
        assert "2026-01-10" not in text

    async def test_nonempty_list_contains_booking_details(self, bot):
        repo = BookingRepository()
        repo.save_booking(_booking())
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        assert len(bot.sent_messages()) == 1
        text = bot.last_text()
        assert "Стрижка" in text
        assert "1500 ₽" in text
        assert "2026-01-10" in text
        assert "10:00" in text

    async def test_only_own_bookings_are_listed(self, bot):
        repo = BookingRepository()
        repo.save_booking(_booking(service_title="Окрашивание", price=3500, user_id=7))
        repo.save_booking(_booking(user_id=42))
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        text = bot.last_text()
        assert "Стрижка" in text
        assert "Окрашивание" not in text

    async def test_multiple_bookings_are_numbered(self, bot):
        repo = BookingRepository()
        repo.save_booking(_booking(date="2026-01-10", time="10:00"))
        repo.save_booking(
            _booking(service_title="Бритьё бороды", price=800, date="2026-01-11", time="12:00")
        )
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        text = bot.last_text()
        assert "1." in text
        assert "2." in text
        assert "Бритьё бороды" in text
        assert "2026-01-11" in text

    async def test_pending_bookings_are_not_listed(self, bot):
        repo = BookingRepository()
        repo.save_booking(_booking(status="pending"))
        message = make_message("/my_bookings", bot, user_id=42)

        await cmd_my_bookings(message=message, repo=repo)

        assert "нет" in bot.last_text()


class TestMyBookingsRegistration:
    """AC 2: the /my_bookings handler is registered on the bot router."""

    def test_handler_is_registered_on_the_router(self):
        from aiogram.filters.command import Command

        from bot.handlers import router

        registered = False
        for handler in router.message.handlers:
            if handler.callback is not cmd_my_bookings:
                continue
            filters = handler.filters
            filter_list = filters if isinstance(filters, list) else [filters]
            for filter_object in filter_list:
                command_filter = getattr(filter_object, "callback", None)
                if isinstance(command_filter, Command):
                    assert "my_bookings" in command_filter.commands
                    registered = True
        assert registered, "cmd_my_bookings is not registered on the router"
