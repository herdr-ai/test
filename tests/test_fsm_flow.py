"""Integration tests: the full booking FSM cycle with a mocked Telegram API."""

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot.handlers import (
    cmd_back,
    cmd_book,
    cmd_start,
    on_back_from_edit_menu,
    on_back_to_dates,
    on_back_to_services,
    on_booking_master_chosen,
    on_calendar_date,
    on_calendar_month,
    on_confirm_chosen,
    on_date_chosen_edit,
    on_edit_field,
    on_name_entered,
    on_phone_entered,
    on_open_edit_menu,
    on_service_chosen,
    on_start_book,
    on_time_chosen,
)
from bot.keyboards import (
    BACK_TO_CONFIRM,
    BACK_TO_DATES,
    BACK_TO_SERVICES,
    EDIT_MENU,
    START_BOOK,
)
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
        assert await current_state(state) == BookingStates.choosing_master

        # 3b. task #57: pick one of the service masters (Иван shaves beards)
        await on_booking_master_chosen(
            callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date

        # 4. task #58: flip the calendar to the next month and back, then
        #    pick a date on the calendar itself
        await on_calendar_month(
            callback=make_callback(
                "cal:month:2026:2", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date
        await on_calendar_month(
            callback=make_callback(
                "cal:month:2026:1", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date
        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-11", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_time

        # 5. choose a time
        await on_time_chosen(
            callback=make_callback("time:10:00", bot, make_message("(kb)", bot)),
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
    assert booking.date == "2026-01-11"
    assert booking.time == "10:00"
    assert booking.name == "Иван"
    assert booking.phone == "+79991234567"
    assert booking.status == "confirmed"
    # task #57: the booking carries the master picked on the new step
    assert booking.master_id == "ivan"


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
    # task #57: Семён is the only master providing the coloring service
    await on_booking_master_chosen(
        callback=make_callback("master:semen", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_calendar_date(
        callback=make_callback(
            "cal:date:2026-01-10", bot, make_message("(kb)", bot)
        ),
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
    assert bookings[1].master_id == "semen"


# -- task #38: integration scenarios with rollback to previous steps ----------


async def _to_confirming(bot, state, repo):
    """Drive the dialog from /book up to the confirmation card."""
    await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    # task #57: pick the master of the service on the way
    await on_booking_master_chosen(
        callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_calendar_date(
        callback=make_callback(
            "cal:date:2026-01-10", bot, make_message("(kb)", bot)
        ),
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
        assert await current_state(state) == BookingStates.choosing_master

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
        # task #57: the masters of the new service are offered; only Семён
        # provides the coloring one
        await on_booking_master_chosen(
            callback=make_callback("master:semen", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-10", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_time

        # "Назад" on time rolls back to dates, keeping the chosen service
        # and master (task #57)
        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_date
        assert await state.get_data() == {
            "service_id": "coloring",
            "master_id": "semen",
        }

        # finish the flow with the rolled-back data
        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-11", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        await on_time_chosen(
            callback=make_callback("time:14:00", bot, make_message("(kb)", bot)),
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
        assert bookings[0].time == "14:00"
        assert bookings[0].master_id == "semen"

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
            # task #57: the service choice lands on the master selection
            assert await current_state(state) == BookingStates.choosing_master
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
        await on_booking_master_chosen(
            callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-12", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        await on_time_chosen(
            callback=make_callback("time:18:00", bot, make_message("(kb)", bot)),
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
        assert repo.get_bookings()[0].master_id == "ivan"


# -- task #48: field editing via the "Изменить" menu --------------------------


class TestEditMenuFlow:
    """Task #48: "Изменить" opens the field menu; the edit lands back on
    the confirmation card with the updated data."""

    async def test_change_then_edit_date_then_confirm(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        # 1. the card hides the edit options until "Изменить" is pressed
        card = bot.sent_messages()[-1]
        card_callbacks = _callbacks(card.reply_markup)
        assert card_callbacks == ["confirm:yes", "confirm:cancel", EDIT_MENU]

        # 2. press "Изменить" -> the field selection menu
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_edit_field
        menu = bot.edited_messages()[-1]
        assert "изменить" in menu.text.lower()
        assert BACK_TO_CONFIRM in _callbacks(menu.reply_markup)
        assert any(c.startswith("edit:") for c in _callbacks(menu.reply_markup))

        # 3. pick a field on the menu -> its input step opens
        await on_edit_field(
            callback=make_callback("edit:date", bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.editing_date
        assert "Выберите дату" in bot.edited_messages()[-1].text

        # 4. choose the new date -> back to the card with updated data
        await on_date_chosen_edit(
            callback=make_callback("date:2026-01-11", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.confirming
        updated_card = bot.sent_messages()[-1]
        assert "2026-01-11" in updated_card.text
        assert _callbacks(updated_card.reply_markup) == [
            "confirm:yes",
            "confirm:cancel",
            EDIT_MENU,
        ]

        # 5. confirm: the booking is saved with the edited date
        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )
        bookings = repo.get_bookings()
        assert len(bookings) == 1
        assert bookings[0].date == "2026-01-11"
        assert bookings[0].time == "10:00"
        assert bookings[0].name == "Иван"
        assert bookings[0].master_id == "ivan"  # task #57: the master survives the edit

    async def test_back_from_menu_keeps_the_card_usable(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()

        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )
        await on_back_from_edit_menu(
            callback=make_callback(
                BACK_TO_CONFIRM, bot, make_message("(menu)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        assert await state.get_data() == before
        assert "Проверьте данные записи" in bot.sent_messages()[-1].text

        # the dialog still finalizes normally afterwards
        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )
        assert len(repo.get_bookings()) == 1

    async def test_back_command_closes_the_edit_menu(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == BookingStates.choosing_edit_field

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.confirming
        # /back answers with a fresh message, not an edit
        assert "Проверьте данные записи" in bot.sent_messages()[-1].text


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


class TestCalendarFlow:
    """Task #58: the inline calendar drives the date step of the FSM."""

    async def _to_choosing_date(self, bot, state, repo):
        """Drive the dialog to the dates step (calendar is shown there)."""
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
        await on_service_chosen(
            callback=make_callback("service:haircut", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )
        await on_booking_master_chosen(
            callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

    async def test_master_chosen_renders_the_calendar(self, bot, state, repo):
        await self._to_choosing_date(bot, state, repo)

        assert await current_state(state) == BookingStates.choosing_date
        keyboard = bot.edited_messages()[-1].reply_markup
        texts = [btn.text for row in keyboard.inline_keyboard for btn in row]
        # January 2026 holds Иван's earliest bookable date
        assert "Январь 2026" in texts
        assert "cal:date:2026-01-10" in _callbacks(keyboard)

    async def test_date_pick_saves_state_and_moves_to_time(self, bot, state, repo):
        await self._to_choosing_date(bot, state, repo)

        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-10", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_time
        data = await state.get_data()
        assert data["date"] == "2026-01-10"
        assert data["master_id"] == "ivan"
        # the master's own free slots are offered on the time step
        callbacks = _callbacks(bot.edited_messages()[-1].reply_markup)
        assert "time:10:00" in callbacks
        assert "time:14:00" in callbacks

    async def test_month_navigation_keeps_state_and_master(self, bot, state, repo):
        await self._to_choosing_date(bot, state, repo)

        await on_calendar_month(
            callback=make_callback(
                "cal:month:2026:3", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        assert await state.get_data() == {
            "service_id": "haircut",
            "master_id": "ivan",
        }
        texts = [
            btn.text
            for row in bot.edited_messages()[-1].reply_markup.inline_keyboard
            for btn in row
        ]
        assert "Март 2026" in texts

    async def test_unbookable_date_keeps_the_dialog_on_the_calendar(
        self, bot, state, repo
    ):
        """2026-01-13 is not in the master's schedule: the press is ignored."""
        await self._to_choosing_date(bot, state, repo)

        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-13", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        assert "date" not in await state.get_data()

    async def test_back_to_dates_re_renders_the_calendar(self, bot, state, repo):
        await self._to_choosing_date(bot, state, repo)
        await on_calendar_date(
            callback=make_callback(
                "cal:date:2026-01-10", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        callbacks = _callbacks(bot.edited_messages()[-1].reply_markup)
        assert "cal:date:2026-01-10" in callbacks
        assert BACK_TO_SERVICES in callbacks
