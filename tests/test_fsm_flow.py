"""Integration tests: the full booking FSM cycle with a mocked Telegram API."""

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot.handlers import (
    cmd_back,
    cmd_book,
    cmd_start,
    on_back_to_dates,
    on_back_to_services,
    on_confirm_chosen,
    on_date_chosen,
    on_dates_page,
    on_name_entered,
    on_phone_entered,
    on_service_chosen,
    on_start_book,
    on_time_chosen,
)
from bot.keyboards import BACK_TO_DATES, BACK_TO_SERVICES, START_BOOK
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


class FullBookingCycle:
    """Drives the whole dialog step by step against the mocked API."""

    async def run(self, bot, state, repo):
        # 1. /start -> greeting with the main menu keyboard (task #41)
        await cmd_start(message=make_message("/start", bot), state=state)
        assert await current_state(state) is None
        menu = bot.sent_messages()[-1]
        assert menu.reply_markup is not None

        # 2. press the "Записаться" button -> services list
        await on_start_book(
            callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )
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
    # the dialog is entered via the "Записаться" button (task #41): the
    # services keyboard appears once, in the edit triggered by the button
    service_lists = [
        m
        for m in sent + edited
        if m.reply_markup and "service:" in str(m.reply_markup)
    ]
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


# -- task #38: integration scenarios with rollback to previous steps ----------


async def _to_confirming(bot, state, repo):
    """Drive the dialog from /book up to the confirmation card."""
    await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, make_message("(kb)", bot)),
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
    await on_name_entered(message=make_message("Иван", bot), state=state)
    await on_phone_entered(
        message=make_message("+79991234567", bot), state=state, repo=repo
    )
    assert await current_state(state) == BookingStates.confirming


def _callbacks(keyboard):
    return [btn.callback_data for row in keyboard.inline_keyboard for btn in row]


class TestBackButtonFlow:
    """Task #38: the "Назад" buttons roll the whole flow back and forth."""

    async def test_back_and_forth_then_complete_booking(self, bot, state, repo):
        """dates -> services -> dates -> time -> dates -> ... -> confirmation."""
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
        await on_service_chosen(
            callback=make_callback("service:beard", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date

        # "Назад" on dates rolls back to the services list
        await on_back_to_services(
            callback=make_callback(BACK_TO_SERVICES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_service
        assert await state.get_data() == {}

        # pick another service and go on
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
        assert await current_state(state) == BookingStates.choosing_time

        # "Назад" on time rolls back to dates, keeping the chosen service
        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date
        assert await state.get_data() == {"service_id": "coloring"}

        # finish the flow with the rolled-back data
        await on_date_chosen(
            callback=make_callback("date:2026-01-11", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_time_chosen(
            callback=make_callback("time:15:00", bot, make_message("(kb)", bot)),
            state=state,
        )
        await on_name_entered(message=make_message("Иван", bot), state=state)
        await on_phone_entered(
            message=make_message("+79991234567", bot), state=state, repo=repo
        )
        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        bookings = repo.get_bookings()
        assert len(bookings) == 1
        assert bookings[0].service_id == "coloring"
        assert bookings[0].date == "2026-01-11"
        assert bookings[0].time == "15:00"

    async def test_repeated_backs_keep_the_flow_usable(self, bot, state, repo):
        """Hammering "Назад" between services and dates stays consistent."""
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
        for service_id in ("haircut", "beard", "haircut"):
            await on_service_chosen(
                callback=make_callback(
                    f"service:{service_id}", bot, make_message("(kb)", bot)
                ),
                state=state,
                repo=repo,
            )
            assert await current_state(state) == BookingStates.choosing_date
            await on_back_to_services(
                callback=make_callback(
                    BACK_TO_SERVICES, bot, make_message("(kb)", bot)
                ),
                state=state,
                repo=repo,
            )
            assert await current_state(state) == BookingStates.choosing_service

        # the dialog still completes normally afterwards
        await on_service_chosen(
            callback=make_callback("service:beard", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_date_chosen(
            callback=make_callback("date:2026-01-12", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_time_chosen(
            callback=make_callback("time:15:00", bot, make_message("(kb)", bot)),
            state=state,
        )
        await on_name_entered(message=make_message("Иван", bot), state=state)
        await on_phone_entered(
            message=make_message("+79991234567", bot), state=state, repo=repo
        )
        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )
        assert len(repo.get_bookings()) == 1
        assert repo.get_bookings()[0].service_id == "beard"


class TestBackCommandFlow:
    """Task #38: /back rolls every state of the flow back one step."""

    async def test_back_command_walks_every_state_down(self, bot, state, repo):
        """From the deepest state /back steps back through the whole flow."""
        await _to_confirming(bot, state, repo)

        # confirming -> entering_phone
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.entering_phone
        assert "phone" not in await state.get_data()

        # entering_phone -> entering_name
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.entering_name
        assert "имя" in bot.sent_messages()[-1].text.lower()

        # entering_name -> choosing_time (slots of the saved date)
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.choosing_time
        sent = bot.sent_messages()[-1]
        assert "Дата: 2026-01-10" in sent.text
        assert "time:10:00" in _callbacks(sent.reply_markup)

        # choosing_time -> choosing_date
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.choosing_date
        assert BACK_TO_SERVICES in _callbacks(bot.sent_messages()[-1].reply_markup)

        # choosing_date -> choosing_service
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.choosing_service
        assert await state.get_data() == {}

        # the first step has nowhere to roll back to
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.choosing_service
        assert "первый шаг" in bot.sent_messages()[-1].text

    async def test_back_from_confirming_allows_fixing_the_phone(self, bot, state, repo):
        """A phone rollback from the card keeps name/date and finalizes fine."""
        await _to_confirming(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)
        assert await current_state(state) == BookingStates.entering_phone

        await on_phone_entered(
            message=make_message("89991234567", bot), state=state, repo=repo
        )
        assert await current_state(state) == BookingStates.confirming

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )
        booking = repo.get_bookings()[0]
        assert booking.phone == "+79991234567"
        assert booking.name == "Иван"
        assert booking.date == "2026-01-10"

    async def test_back_without_active_dialog(self, bot, state, repo):
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) is None
        assert "/book" in bot.sent_messages()[-1].text
