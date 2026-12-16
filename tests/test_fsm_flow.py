"""Integration tests: the full booking FSM cycle with a mocked Telegram API."""

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot.handlers import (
    cmd_book,
    cmd_start,
    on_confirm_chosen,
    on_date_chosen,
    on_dates_page,
    on_name_entered,
    on_phone_entered,
    on_service_chosen,
    on_time_chosen,
)
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


class FullBookingCycle:
    """Drives the whole dialog step by step against the mocked API."""

    async def run(self, bot, state, repo):
        # 1. /start
        await cmd_start(message=make_message("/start", bot), state=state)
        assert await current_state(state) is None

        # 2. /book -> services list
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.choosing_service

        # 3. choose a service
        await on_service_chosen(
            callback=make_callback("service:beard", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date

        # 4. paginate to the second page and choose a date there
        await on_dates_page(
            callback=make_callback("dates_page:1", bot, make_message("(kb)", bot)),
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date
        await on_date_chosen(
            callback=make_callback("date:2026-01-12", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_time

        # 5. choose a time
        await on_time_chosen(
            callback=make_callback("time:15:00", bot, make_message("(kb)", bot)),
            state=state,
        )
        assert await current_state(state) == BookingStates.entering_name

        # 6. invalid name first, then a valid one
        await on_name_entered(
            message=make_message("Иван123", bot), state=state
        )
        assert await current_state(state) == BookingStates.entering_name
        await on_name_entered(message=make_message("Иван", bot), state=state)
        assert await current_state(state) == BookingStates.entering_phone

        # 7. invalid phone first, then a valid one -> confirmation card
        await on_phone_entered(
            message=make_message("телефон", bot), state=state, repo=repo
        )
        assert await current_state(state) == BookingStates.entering_phone
        await on_phone_entered(
            message=make_message("+79991234567", bot), state=state, repo=repo
        )
        assert await current_state(state) == BookingStates.confirming
        # nothing is saved to the repository before confirmation
        assert repo.get_bookings() == []

        # 8. confirm the booking
        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        # 9. finalized
        assert await current_state(state) is None
        assert len(repo.get_bookings()) == 1
        return repo.get_bookings()[0]


async def test_full_cycle(bot, state, repo):
    booking = await FullBookingCycle().run(bot, state, repo)

    assert booking.service_id == "beard"
    assert booking.service_title == "Бритьё бороды"
    assert booking.price == 800
    assert booking.date == "2026-01-12"
    assert booking.time == "15:00"
    assert booking.name == "Иван"
    assert booking.phone == "+79991234567"
    assert booking.status == "confirmed"


async def test_full_cycle_messages(bot, state, repo, monkeypatch):
    monkeypatch.setenv("ADMIN_CHAT_ID", "555")
    await FullBookingCycle().run(bot, state, repo)

    sent = [m for m in bot.sent if isinstance(m, SendMessage)]
    edited = [m for m in bot.sent if isinstance(m, EditMessageText)]
    answered = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]

    # every step produced a reply or an edit
    assert sent and edited and answered
    # the confirmation card was shown with inline confirm/cancel buttons
    card = [m for m in sent if m.reply_markup and "confirm:yes" in str(m.reply_markup)]
    assert card
    # the final confirmation summary is the last edit
    assert "подтверждена" in edited[-1].text
    # the admin chat received the booking details
    admin_msgs = [m for m in sent if m.chat_id == 555]
    assert len(admin_msgs) == 1
    assert "Стрижка" not in admin_msgs[0].text  # beard was booked, not haircut
    assert "Бритьё бороды" in admin_msgs[0].text
    # the booking dialog never re-shows the services list after /book
    service_lists = [m for m in sent if m.reply_markup and "service:" in str(m.reply_markup)]
    assert len(service_lists) == 1


async def test_start_interrupts_booking(bot, state, repo):
    await state.set_state(BookingStates.choosing_date)
    await state.update_data(service_id="haircut")

    await cmd_start(message=make_message("/start", bot), state=state)

    assert await current_state(state) is None
    assert await state.get_data() == {}


async def test_second_booking_after_completion(bot, state, repo):
    first = await FullBookingCycle().run(bot, state, repo)

    # start a new booking right away
    await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
    assert await current_state(state) == BookingStates.choosing_service
    await on_service_chosen(
        callback=make_callback("service:coloring", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_date_chosen(
        callback=make_callback("date:2026-01-10", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_time_chosen(
        callback=make_callback("time:10:00", bot, make_message("(kb)", bot)),
        state=state,
    )
    await on_name_entered(message=make_message("Мария", bot), state=state)
    await on_phone_entered(
        message=make_message("89991234567", bot), state=state, repo=repo
    )
    await on_confirm_chosen(
        callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
        bot=bot,
    )

    assert await current_state(state) is None
    bookings = repo.get_bookings()
    assert len(bookings) == 2
    assert bookings[0] == first
    assert bookings[1].service_id == "coloring"
    assert bookings[1].phone == "+79991234567"
