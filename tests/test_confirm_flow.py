"""Unit tests for the confirmation card, confirm/cancel handlers (task #36).

Covers: repository calls on confirmation, message delivery to the user and
the admin chat (ADMIN_CHAT_ID), and FSM state reset on cancel.
"""

from unittest.mock import MagicMock

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot.handlers import (
    on_start_book,
    on_back_from_edit,
    on_back_from_edit_menu,
    on_booking_master_chosen,
    on_calendar_date,
    on_cancel_chosen,
    on_confirm_chosen,
    on_date_chosen_edit,
    on_edit_field,
    on_name_edited,
    on_name_entered,
    on_open_edit_menu,
    on_phone_edited,
    on_phone_entered,
    on_service_chosen,
    on_service_chosen_edit,
    on_time_chosen,
    on_time_chosen_edit,
)
from bot.keyboards import (
    BACK_TO_CONFIRM,
    BACK_TO_DATES,
    BACK_TO_SERVICES,
    EDITABLE_FIELDS,
    EDIT_DATE,
    EDIT_MENU,
    START_BOOK,
    confirm_keyboard,
)
from bot.repository import Booking
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


async def _to_confirming(bot, state, repo):
    """Drive the FSM from the "Записаться" button up to the confirmation card."""
    await on_start_book(
        callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
        state=state,
        repo=repo,
    )
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    # task #57: pick the master of the service on the way (Иван cuts hair)
    await on_booking_master_chosen(
        callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    # task #58: the date is picked on the master's inline calendar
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


class TestConfirmKeyboard:
    def test_confirm_and_cancel_buttons(self):
        kb = confirm_keyboard()
        texts = [btn.text for row in kb.inline_keyboard for btn in row]
        callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        # task #42: the confirm/cancel row is kept, edit buttons are added
        assert "Подтвердить" in texts
        assert "Отменить" in texts
        assert "confirm:yes" in callbacks
        assert "confirm:cancel" in callbacks

    def test_change_button_is_present(self):
        # task #48: a single "Изменить" button replaces the edit buttons
        kb = confirm_keyboard()
        texts = [btn.text for row in kb.inline_keyboard for btn in row]
        callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert any("Изменить" in t for t in texts)
        assert EDIT_MENU in callbacks

    def test_field_edit_options_are_hidden(self):
        # task #48: no per-field edit buttons on the card anymore
        kb = confirm_keyboard()
        callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        for edit_callback in EDITABLE_FIELDS:
            assert edit_callback not in callbacks


class TestConfirmationCard:
    async def test_card_shown_after_valid_phone(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        assert await current_state(state) == BookingStates.confirming
        assert repo.get_bookings() == []
        card = bot.sent_messages()[-1]
        assert "Проверьте данные записи" in card.text
        for expected in (
            "Стрижка",
            "1500 ₽",
            "2026-01-10",
            "10:00",
            "Иван",
            "+79991234567",
            # task #57: the master of the booking is on the card
            "Мастер: Иван",
        ):
            assert expected in card.text
        callbacks = [
            btn.callback_data
            for row in card.reply_markup.inline_keyboard
            for btn in row
        ]
        # task #48: confirm/cancel plus a single "Изменить" button;
        # the per-field edit options are hidden until it is pressed
        assert callbacks == ["confirm:yes", "confirm:cancel", EDIT_MENU]


class TestConfirmChosen:
    async def test_booking_saved_with_confirmed_status(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        spy = MagicMock(wraps=repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=spy,
            bot=bot,
        )

        spy.save_booking.assert_called_once()
        saved = spy.save_booking.call_args.args[0]
        assert saved == Booking(
            service_id="haircut",
            service_title="Стрижка",
            price=1500,
            date="2026-01-10",
            time="10:00",
            name="Иван",
            phone="+79991234567",
            user_id=42,
            status="confirmed",
            master_id="ivan",  # task #57: the picked master is saved with it
        )
        assert saved.status == "confirmed"
        assert saved.master_id == "ivan"
        assert repo.get_bookings() == [saved]

    async def test_state_reset_and_user_notified(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}
        edited = bot.edited_messages()[-1]
        assert isinstance(edited, EditMessageText)
        assert "подтверждена" in edited.text
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].text == "Запись подтверждена"

    async def test_admin_notified_when_chat_id_configured(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "777")
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        admin_msgs = [m for m in bot.sent_messages() if m.chat_id == 777]
        assert len(admin_msgs) == 1
        text = admin_msgs[0].text
        for expected in (
            "Новая запись",
            "Стрижка",
            "1500 ₽",
            "2026-01-10",
            "10:00",
            "Иван",
            "+79991234567",
            "Мастер: Иван",  # task #57: the master is reported to the admin too
        ):
            assert expected in text

    async def test_no_admin_message_without_chat_id(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert [m for m in bot.sent_messages() if m.chat_id != 100] == []

    async def test_empty_admin_chat_id_ignored(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "   ")
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert [m for m in bot.sent_messages() if m.chat_id != 100] == []


class TestCancelChosen:
    async def test_state_reset_and_user_notified(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}
        edited = bot.edited_messages()[-1]
        assert isinstance(edited, EditMessageText)
        assert "отменена" in edited.text
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].text == "Отменено"

    async def test_nothing_saved_on_cancel(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert repo.get_bookings() == []

    async def test_no_admin_message_on_cancel(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "777")
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert [m for m in bot.sent_messages() if m.chat_id == 777] == []

    async def test_new_booking_possible_after_cancel(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        # the "Записаться" button starts a fresh booking from any state
        await on_start_book(
            callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_service


def _callbacks(keyboard) -> list:
    return [btn.callback_data for row in keyboard.inline_keyboard for btn in row]


class TestEditFieldMenu:
    """Task #48: the "Изменить" button opens the field selection menu."""

    async def _press_change(self, bot, state, repo):
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )

    async def test_change_opens_the_field_selection_menu(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()

        await self._press_change(bot, state, repo)

        assert await current_state(state) == BookingStates.choosing_edit_field
        edited = bot.edited_messages()[-1]
        assert "изменить" in edited.text.lower()
        assert _callbacks(edited.reply_markup) == [
            *EDITABLE_FIELDS,
            BACK_TO_CONFIRM,
        ]
        assert await state.get_data() == before  # nothing is lost

    async def test_menu_is_not_shown_before_the_change_press(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        # the card only offers confirm/cancel/change; no field is editable
        # until "Изменить" is pressed
        card = bot.sent_messages()[-1]
        callbacks = _callbacks(card.reply_markup)
        assert callbacks == ["confirm:yes", "confirm:cancel", EDIT_MENU]
        assert await current_state(state) == BookingStates.confirming

    async def test_back_from_menu_returns_to_the_card(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()
        await self._press_change(bot, state, repo)

        await on_back_from_edit_menu(
            callback=make_callback(
                BACK_TO_CONFIRM, bot, make_message("(menu)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        assert await state.get_data() == before
        card = bot.sent_messages()[-1]
        assert "Проверьте данные записи" in card.text
        assert _callbacks(card.reply_markup) == [
            "confirm:yes",
            "confirm:cancel",
            EDIT_MENU,
        ]

    async def test_field_is_edited_only_via_the_menu(self, bot, state, repo):
        """The full chain: card -> "Изменить" -> field -> card (task #48)."""
        await _to_confirming(bot, state, repo)
        await self._press_change(bot, state, repo)

        await on_edit_field(
            callback=make_callback(
                EDIT_DATE, bot, make_message("(menu)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.editing_date
        assert "Выберите дату" in bot.edited_messages()[-1].text


class TestEditFieldFlow:
    """Task #42: changing booking fields before the final confirmation.

    Integration tests: from the confirmation card the client rolls back to
    a single field, re-enters it and lands back on the updated card without
    losing the previously filled data. Task #48: the field is always
    reached through the "Изменить" menu first.
    """

    async def _press_edit(self, bot, state, repo, field: str):
        # task #48: the edit options open only via the "Изменить" button
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )
        await on_edit_field(
            callback=make_callback(f"edit:{field}", bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )

    async def test_edit_date_rolls_back_keeping_all_data(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()

        await self._press_edit(bot, state, repo, "date")

        assert await current_state(state) == BookingStates.editing_date
        edited = bot.edited_messages()[-1]
        assert "Выберите дату" in edited.text
        assert any(c.startswith("date:") for c in _callbacks(edited.reply_markup))
        after = await state.get_data()
        assert after == before  # nothing is lost on the way back

    async def test_edit_name_asks_for_new_name_keeping_data(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()

        await self._press_edit(bot, state, repo, "name")

        assert await current_state(state) == BookingStates.editing_name
        assert "новое имя" in bot.edited_messages()[-1].text
        assert await state.get_data() == before

    async def test_change_date_updates_card_and_keeps_other_fields(
        self, bot, state, repo
    ):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "date")

        await on_date_chosen_edit(
            callback=make_callback("date:2026-01-11", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        data = await state.get_data()
        assert data["date"] == "2026-01-11"
        # previously filled fields survive the edit
        assert data["service_id"] == "haircut"
        assert data["time"] == "10:00"
        assert data["name"] == "Иван"
        assert data["phone"] == "+79991234567"
        card = bot.sent_messages()[-1]
        assert "2026-01-11" in card.text
        assert "10:00" in card.text
        assert "Иван" in card.text
        assert "+79991234567" in card.text
        assert repo.get_bookings() == []  # still nothing saved

    async def test_change_name_updates_card_and_keeps_phone(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "name")

        await on_name_edited(
            message=make_message("Мария", bot), state=state, repo=repo
        )

        assert await current_state(state) == BookingStates.confirming
        data = await state.get_data()
        assert data["name"] == "Мария"
        assert data["phone"] == "+79991234567"
        card = bot.sent_messages()[-1]
        assert "Мария" in card.text
        # the old name is gone from the card, while the master of the
        # booking (Иван, task #57) stays on it
        assert "Имя: Иван" not in card.text
        assert "Мастер: Иван" in card.text

    async def test_invalid_new_name_keeps_editing_state_and_old_data(
        self, bot, state, repo
    ):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "name")

        await on_name_edited(
            message=make_message("Иван123", bot), state=state, repo=repo
        )

        assert await current_state(state) == BookingStates.editing_name
        assert (await state.get_data())["name"] == "Иван"  # old value kept
        assert "некорректно" in bot.sent_messages()[-1].text.lower()

    async def test_change_phone_updates_card_and_keeps_name(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "phone")

        await on_phone_edited(
            message=make_message("8 (999) 000-11-22", bot), state=state, repo=repo
        )

        assert await current_state(state) == BookingStates.confirming
        data = await state.get_data()
        assert data["phone"] == "+79990001122"
        assert data["name"] == "Иван"
        card = bot.sent_messages()[-1]
        assert "+79990001122" in card.text

    async def test_invalid_new_phone_keeps_editing_state(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "phone")

        await on_phone_edited(
            message=make_message("не телефон", bot), state=state, repo=repo
        )

        assert await current_state(state) == BookingStates.editing_phone
        assert (await state.get_data())["phone"] == "+79991234567"

    async def test_change_time_uses_slots_of_the_saved_date(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "time")

        assert await current_state(state) == BookingStates.editing_time
        edited = bot.edited_messages()[-1]
        assert "2026-01-10" in edited.text  # the saved date is kept
        assert "time:12:00" in _callbacks(edited.reply_markup)

        await on_time_chosen_edit(
            callback=make_callback("time:12:00", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        assert (await state.get_data())["time"] == "12:00"
        assert "12:00" in bot.sent_messages()[-1].text

    async def test_change_service_updates_card_and_keeps_rest(self, bot, state, repo):
        """Task #57: a new service re-opens the master selection; every other
        field survives the round trip."""
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "service")

        assert await current_state(state) == BookingStates.editing_service
        assert "service:beard" in _callbacks(bot.edited_messages()[-1].reply_markup)

        await on_service_chosen_edit(
            callback=make_callback("service:beard", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        # the old master is dropped; only the masters of the new service
        # are offered (Иван is the one who shaves beards)
        assert await current_state(state) == BookingStates.choosing_master
        data = await state.get_data()
        assert data["service_id"] == "beard"
        assert data["master_id"] is None
        menu = bot.edited_messages()[-1]
        assert "Выберите мастера" in menu.text
        assert _callbacks(menu.reply_markup) == ["master:ivan", BACK_TO_SERVICES]

        await on_booking_master_chosen(
            callback=make_callback("master:ivan", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        # the card is back with the updated service and master
        assert await current_state(state) == BookingStates.confirming
        data = await state.get_data()
        assert data["service_id"] == "beard"
        assert data["master_id"] == "ivan"
        # previously filled fields survive the edit
        assert data["date"] == "2026-01-10"
        assert data["time"] == "10:00"
        assert data["name"] == "Иван"
        assert data["phone"] == "+79991234567"
        card = bot.sent_messages()[-1]
        assert "Бритьё бороды" in card.text
        assert "800 ₽" in card.text
        assert "Мастер: Иван" in card.text

    async def test_back_from_editing_returns_to_card_without_losing_data(
        self, bot, state, repo
    ):
        await _to_confirming(bot, state, repo)
        before = await state.get_data()
        await self._press_edit(bot, state, repo, "time")

        await on_back_from_edit(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        assert await state.get_data() == before
        assert "Проверьте данные записи" in bot.sent_messages()[-1].text

    async def test_unknown_edit_field_is_rejected(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )

        await on_edit_field(
            callback=make_callback("edit:unknown", bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_edit_field
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

    async def test_stale_change_press_in_menu_is_ignored(self, bot, state, repo):
        # task #48: a repeated "edit:menu" inside the menu changes nothing
        await _to_confirming(bot, state, repo)
        await on_open_edit_menu(
            callback=make_callback(EDIT_MENU, bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
        )
        before = await state.get_data()

        await on_edit_field(
            callback=make_callback(EDIT_MENU, bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_edit_field
        assert await state.get_data() == before

    async def test_confirmed_booking_uses_updated_fields(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await self._press_edit(bot, state, repo, "date")
        await on_date_chosen_edit(
            callback=make_callback("date:2026-01-11", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(card)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        bookings = repo.get_bookings()
        assert len(bookings) == 1
        saved = bookings[0]
        assert saved.date == "2026-01-11"
        assert saved.time == "10:00"
        assert saved.name == "Иван"
        assert saved.phone == "+79991234567"
        assert saved.status == "confirmed"
        assert saved.master_id == "ivan"  # task #57
