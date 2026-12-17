"""Unit tests for the keyboard generators (stage 1 + reply menu, task #46)."""

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.keyboards import (
    BACK_TO_CONFIRM,
    BACK_TO_SERVICES,
    CANCEL_INPUT,
    DATES_PER_PAGE,
    EDITABLE_FIELDS,
    EDIT_DATE,
    EDIT_FIELD_PREFIX,
    EDIT_MENU,
    EDIT_NAME,
    EDIT_PHONE,
    EDIT_SERVICE,
    EDIT_TIME,
    MASTER_PREFIX,
    REPLY_BOOKINGS_TEXT,
    REPLY_BOOK_TEXT,
    REPLY_HELP_TEXT,
    REPLY_SHARE_CONTACT_TEXT,
    SLOTS_PER_ROW,
    build_dates_keyboard,
    build_service_masters_keyboard,
    build_services_keyboard,
    build_slots_keyboard,
    cancel_keyboard,
    confirm_keyboard,
    dates_keyboard,
    edit_field_keyboard,
    main_menu_reply_keyboard,
    service_masters_keyboard,
    services_keyboard,
    share_contact_reply_keyboard,
    slots_keyboard,
)
from bot.repository import Master, Service, build_default_repository


def _callbacks(keyboard):
    return [btn.callback_data for row in keyboard.inline_keyboard for btn in row]


def _texts(keyboard):
    return [btn.text for row in keyboard.inline_keyboard for btn in row]


class TestServicesKeyboard:
    def test_one_button_per_service(self):
        services = [
            Service("haircut", "Стрижка", 1500),
            Service("beard", "Бритьё бороды", 800),
        ]
        kb = services_keyboard(services)
        assert len(kb.inline_keyboard) == 2

    def test_title_and_price_on_button(self):
        kb = services_keyboard([Service("haircut", "Стрижка", 1500)])
        assert kb.inline_keyboard[0][0].text == "Стрижка — 1500 ₽"

    def test_callback_data_contains_service_id(self):
        kb = services_keyboard([Service("coloring", "Окрашивание", 3500)])
        assert kb.inline_keyboard[0][0].callback_data == "service:coloring"

    def test_empty_services(self):
        assert services_keyboard([]).inline_keyboard == []

    def test_build_from_repository(self):
        repo = build_default_repository()
        kb = build_services_keyboard(repo)
        assert _callbacks(kb) == [
            "service:haircut",
            "service:beard",
            "service:coloring",
        ]


class TestServiceMastersKeyboard:
    """Task #57: the master selection keyboard of the booking flow, built
    from the masters filtered by the chosen service."""

    def test_one_button_per_master(self):
        masters = [
            Master("ivan", "Иван", ("haircut",)),
            Master("semen", "Семён", ("haircut",)),
        ]
        kb = service_masters_keyboard(masters)
        # the master buttons plus the trailing "Назад" button (task #37 rule)
        assert _callbacks(kb) == [
            "master:ivan",
            "master:semen",
            BACK_TO_SERVICES,
        ]

    def test_button_text_is_the_master_name(self):
        kb = service_masters_keyboard([Master("ivan", "Иван", ("haircut",))])
        assert _texts(kb)[:1] == ["Иван"]

    def test_callback_data_uses_the_master_prefix(self):
        kb = service_masters_keyboard([Master("semen", "Семён", ("coloring",))])
        assert kb.inline_keyboard[0][0].callback_data == f"{MASTER_PREFIX}semen"

    def test_back_button_is_in_its_own_last_row(self):
        kb = service_masters_keyboard([Master("ivan", "Иван", ("haircut",))])
        assert _callbacks(kb)[-1] == BACK_TO_SERVICES
        assert len(kb.inline_keyboard[-1]) == 1
        assert kb.inline_keyboard[-1][0].text == "Назад"

    def test_empty_masters_leave_only_the_back_button(self):
        kb = service_masters_keyboard([])
        assert _callbacks(kb) == [BACK_TO_SERVICES]
        assert _texts(kb) == ["Назад"]

    def test_build_filters_masters_by_service(self):
        repo = build_default_repository()
        # haircut is provided by both masters of the default repository
        assert _callbacks(build_service_masters_keyboard(repo, "haircut")) == [
            "master:ivan",
            "master:semen",
            BACK_TO_SERVICES,
        ]

    def test_build_shows_only_the_master_of_one_service(self):
        repo = build_default_repository()
        # beard: only Иван; coloring: only Семён (task #56 service links)
        assert _callbacks(build_service_masters_keyboard(repo, "beard")) == [
            "master:ivan",
            BACK_TO_SERVICES,
        ]
        assert _callbacks(build_service_masters_keyboard(repo, "coloring")) == [
            "master:semen",
            BACK_TO_SERVICES,
        ]

    def test_build_for_service_without_masters_has_only_back(self):
        repo = build_default_repository()
        assert _callbacks(build_service_masters_keyboard(repo, "nail")) == [
            BACK_TO_SERVICES
        ]


class TestDatesKeyboard:
    def test_callback_data_contains_date(self):
        kb = dates_keyboard(["2026-01-10"])
        assert "date:2026-01-10" in _callbacks(kb)

    def test_pagination_first_page(self):
        dates = [f"2026-01-{d:02d}" for d in range(10, 16)]  # 6 dates
        kb = dates_keyboard(dates, page=0, per_page=DATES_PER_PAGE)
        assert "date:2026-01-10" in _callbacks(kb)
        assert "date:2026-01-11" in _callbacks(kb)
        assert "date:2026-01-12" not in _callbacks(kb)
        # only a "next" button on the first page
        assert _callbacks(kb).count("dates_page:1") == 1
        assert "dates_page:0" not in _callbacks(kb)

    def test_pagination_middle_page_has_both_buttons(self):
        dates = [f"2026-01-{d:02d}" for d in range(10, 16)]  # 3 pages of 2
        kb = dates_keyboard(dates, page=1, per_page=DATES_PER_PAGE)
        assert "dates_page:0" in _callbacks(kb)
        assert "dates_page:2" in _callbacks(kb)
        assert "date:2026-01-12" in _callbacks(kb)
        assert "date:2026-01-13" in _callbacks(kb)

    def test_pagination_last_page_has_no_next(self):
        dates = [f"2026-01-{d:02d}" for d in range(10, 14)]  # exactly 2 pages
        kb = dates_keyboard(dates, page=1, per_page=DATES_PER_PAGE)
        assert "dates_page:0" in _callbacks(kb)
        assert not any(c.startswith("dates_page:2") for c in _callbacks(kb))
        assert "date:2026-01-12" in _callbacks(kb)
        assert "date:2026-01-13" in _callbacks(kb)

    def test_page_index_is_clamped(self):
        kb = dates_keyboard(["2026-01-10"], page=99, per_page=3)
        assert "date:2026-01-10" in _callbacks(kb)
        kb = dates_keyboard(["2026-01-10"], page=-5, per_page=3)
        assert "date:2026-01-10" in _callbacks(kb)

    def test_single_page_has_no_navigation(self):
        kb = dates_keyboard(["2026-01-10", "2026-01-11"], per_page=3)
        assert not any(c.startswith("dates_page:") for c in _callbacks(kb))

    def test_dates_are_sorted(self):
        kb = dates_keyboard(["2026-01-12", "2026-01-10", "2026-01-11"], per_page=3)
        assert _texts(kb)[:3] == ["2026-01-10", "2026-01-11", "2026-01-12"]

    def test_build_from_repository(self):
        repo = build_default_repository()
        kb = build_dates_keyboard(repo)
        # 3 dates, 2 per page -> first page + a "next" button + a "Назад" button
        assert _callbacks(kb) == [
            "date:2026-01-10",
            "date:2026-01-11",
            "dates_page:1",
            "back:services",
        ]


class TestDatesKeyboardBackButton:
    """Task #37: the dates step (not the first one) must offer a "Назад" button."""

    def test_back_button_present_on_first_page(self):
        kb = dates_keyboard([f"2026-01-{d:02d}" for d in range(10, 13)])
        assert "Назад" in _texts(kb)
        assert "back:services" in _callbacks(kb)

    def test_back_button_present_on_later_pages(self):
        dates = [f"2026-01-{d:02d}" for d in range(10, 16)]  # 3 pages of 2
        kb = dates_keyboard(dates, page=2, per_page=DATES_PER_PAGE)
        assert "Назад" in _texts(kb)
        assert "back:services" in _callbacks(kb)

    def test_back_button_is_in_its_own_last_row(self):
        kb = dates_keyboard([f"2026-01-{d:02d}" for d in range(10, 13)])
        assert kb.inline_keyboard[-1] == [b for b in kb.inline_keyboard[-1] if b.text == "Назад"]
        assert len(kb.inline_keyboard[-1]) == 1
        assert kb.inline_keyboard[-1][0].callback_data == "back:services"

    def test_build_from_repository_has_back_button(self):
        repo = build_default_repository()
        assert _callbacks(build_dates_keyboard(repo))[-1] == "back:services"


class TestSlotsKeyboard:
    def test_callback_data_contains_time(self):
        kb = slots_keyboard(["10:00", "12:00"])
        assert "time:10:00" in _callbacks(kb)
        assert "time:12:00" in _callbacks(kb)

    def test_rows_of_three(self):
        kb = slots_keyboard(["10:00", "11:00", "12:00", "13:00"])
        # slot rows plus a trailing "Назад" row (task #37)
        assert [len(row) for row in kb.inline_keyboard] == [SLOTS_PER_ROW, 1, 1]

    def test_empty_slots_still_have_back_button(self):
        kb = slots_keyboard([])
        assert _texts(kb) == ["Назад"]
        assert _callbacks(kb) == ["back:dates"]

    def test_build_from_repository(self):
        repo = build_default_repository()
        kb = build_slots_keyboard(repo, "2026-01-11")
        assert "time:18:00" in _callbacks(kb)
        assert len([c for c in _callbacks(kb) if c.startswith("time:")]) == 4


class TestSlotsKeyboardBackButton:
    """Task #37: the time step (after the dates one) must offer a "Назад" button."""

    def test_back_button_present(self):
        kb = slots_keyboard(["10:00", "12:00"])
        assert "Назад" in _texts(kb)
        assert "back:dates" in _callbacks(kb)

    def test_back_button_is_in_its_own_last_row(self):
        kb = slots_keyboard(["10:00", "12:00", "13:00", "15:00"])
        last_row = kb.inline_keyboard[-1]
        assert len(last_row) == 1
        assert last_row[0].text == "Назад"
        assert last_row[0].callback_data == "back:dates"

    def test_build_from_repository_has_back_button(self):
        repo = build_default_repository()
        kb = build_slots_keyboard(repo, "2026-01-11")
        assert _callbacks(kb)[-1] == "back:dates"


class TestServicesKeyboardHasNoBackButton:
    """Task #37: the first step must NOT offer a "Назад" button."""

    def test_no_back_button_on_services_step(self):
        repo = build_default_repository()
        kb = build_services_keyboard(repo)
        assert "Назад" not in _texts(kb)
        assert not any(c.startswith("back:") for c in _callbacks(kb))


class TestCancelKeyboard:
    """Task #40: the contact input steps must offer an "Отмена" button."""

    def test_cancel_button_present(self):
        kb = cancel_keyboard()
        assert "Отмена" in _texts(kb)

    def test_cancel_button_callback_data(self):
        kb = cancel_keyboard()
        assert CANCEL_INPUT in _callbacks(kb)
        assert kb.inline_keyboard[0][0].callback_data == CANCEL_INPUT

    def test_cancel_keyboard_has_single_button(self):
        kb = cancel_keyboard()
        assert len(kb.inline_keyboard) == 1
        assert len(kb.inline_keyboard[0]) == 1

    def test_cancel_button_text_is_cancel(self):
        kb = cancel_keyboard()
        assert kb.inline_keyboard[0][0].text == "Отмена"


class TestConfirmKeyboardEditMenuButton:
    """Task #48: the card carries a single "Изменить" button instead of
    the per-field edit buttons of task #42."""

    def test_confirm_cancel_row_is_kept_first(self):
        kb = confirm_keyboard()
        first_row = kb.inline_keyboard[0]
        assert [btn.text for btn in first_row][:2] == ["Подтвердить", "Отменить"]
        assert [btn.callback_data for btn in first_row][:2] == [
            "confirm:yes",
            "confirm:cancel",
        ]

    def test_change_button_present(self):
        kb = confirm_keyboard()
        change_buttons = [
            btn
            for row in kb.inline_keyboard
            for btn in row
            if btn.callback_data == EDIT_MENU
        ]
        assert len(change_buttons) == 1
        assert "Изменить" in change_buttons[0].text

    def test_field_edit_buttons_are_hidden(self):
        # task #48: the edit options are NOT on the card anymore
        kb = confirm_keyboard()
        assert EDIT_MENU in _callbacks(kb)
        for edit_callback in EDITABLE_FIELDS:
            assert edit_callback not in _callbacks(kb)

    def test_keyboard_has_a_single_row(self):
        kb = confirm_keyboard()
        assert [len(row) for row in kb.inline_keyboard] == [3]


class TestEditFieldKeyboard:
    """Task #48: the field selection keyboard shown after "Изменить"."""

    def test_every_editable_field_has_a_button(self):
        kb = edit_field_keyboard()
        callbacks = _callbacks(kb)
        for edit_callback in EDITABLE_FIELDS:
            assert edit_callback in callbacks

    def test_edit_buttons_use_the_edit_prefix(self):
        kb = edit_field_keyboard()
        edit_callbacks = [
            c for c in _callbacks(kb) if c.startswith(EDIT_FIELD_PREFIX)
        ]
        assert sorted(edit_callbacks) == sorted(EDITABLE_FIELDS)

    def test_edit_button_callbacks_match_the_fields(self):
        kb = edit_field_keyboard()
        callbacks = _callbacks(kb)
        assert EDIT_SERVICE in callbacks
        assert EDIT_DATE in callbacks
        assert EDIT_TIME in callbacks
        assert EDIT_NAME in callbacks
        assert EDIT_PHONE in callbacks

    def test_edit_buttons_name_the_fields(self):
        kb = edit_field_keyboard()
        texts = _texts(kb)
        assert any("Услуга" in t for t in texts)
        assert any("Дата" in t for t in texts)
        assert any("Время" in t for t in texts)
        assert any("Имя" in t for t in texts)
        assert any("Телефон" in t for t in texts)

    def test_back_button_returns_to_the_confirmation(self):
        kb = edit_field_keyboard()
        assert BACK_TO_CONFIRM in _callbacks(kb)
        assert "Назад" in _texts(kb)
        # the back button is the last one, in its own row
        assert _callbacks(kb)[-1] == BACK_TO_CONFIRM
        assert len(kb.inline_keyboard[-1]) == 1

    def test_layout_two_buttons_per_row_plus_back(self):
        kb = edit_field_keyboard()
        # 5 fields in rows of two + a trailing "Назад" row
        assert [len(row) for row in kb.inline_keyboard] == [2, 2, 1, 1]


class TestShareContactReplyKeyboard:
    """Task #55: the phone input step offers a "Поделиться контактом"
    button that shares the user's Telegram contact."""

    def _buttons(self, kb):
        return [btn for row in kb.keyboard for btn in row]

    def test_returns_reply_keyboard_markup(self):
        kb = share_contact_reply_keyboard()
        assert isinstance(kb, ReplyKeyboardMarkup)
        assert not isinstance(kb, InlineKeyboardMarkup)

    def test_single_button_with_request_contact(self):
        kb = share_contact_reply_keyboard()
        buttons = self._buttons(kb)
        assert len(buttons) == 1
        assert isinstance(buttons[0], KeyboardButton)
        assert buttons[0].request_contact is True

    def test_button_text_names_contact_sharing(self):
        kb = share_contact_reply_keyboard()
        text = self._buttons(kb)[0].text
        assert "Поделиться контактом" in text
        assert text == REPLY_SHARE_CONTACT_TEXT

    def test_resize_keyboard_enabled(self):
        assert share_contact_reply_keyboard().resize_keyboard is True

    def test_keyboard_is_one_time(self):
        assert share_contact_reply_keyboard().one_time_keyboard is True

    def test_no_inline_keyboard_buttons(self):
        kb = share_contact_reply_keyboard()
        assert all(
            not isinstance(btn, InlineKeyboardButton)
            for btn in self._buttons(kb)
        )


class TestMainMenuReplyKeyboard:
    """Task #46: the main menu is a Reply keyboard of command buttons."""

    def _buttons(self, kb):
        return [btn for row in kb.keyboard for btn in row]

    def test_returns_reply_keyboard_markup(self):
        kb = main_menu_reply_keyboard()
        assert isinstance(kb, ReplyKeyboardMarkup)
        assert not isinstance(kb, InlineKeyboardMarkup)

    def test_resize_keyboard_enabled(self):
        assert main_menu_reply_keyboard().resize_keyboard is True

    def test_all_buttons_are_keyboard_buttons(self):
        kb = main_menu_reply_keyboard()
        buttons = self._buttons(kb)
        assert buttons
        assert all(isinstance(btn, KeyboardButton) for btn in buttons)

    def test_buttons_are_not_inline_buttons(self):
        # The inline main menu of task #41 is replaced by Reply buttons.
        kb = main_menu_reply_keyboard()
        assert all(
            not isinstance(btn, InlineKeyboardButton)
            for btn in self._buttons(kb)
        )

    def test_main_commands_have_buttons(self):
        texts = [btn.text for btn in self._buttons(main_menu_reply_keyboard())]
        assert texts == [REPLY_BOOK_TEXT, REPLY_BOOKINGS_TEXT, REPLY_HELP_TEXT]
        assert "Записаться" in REPLY_BOOK_TEXT
        assert "Мои записи" in REPLY_BOOKINGS_TEXT
        assert "Помощь" in REPLY_HELP_TEXT

    def test_one_button_per_row(self):
        kb = main_menu_reply_keyboard()
        assert all(len(row) == 1 for row in kb.keyboard)
