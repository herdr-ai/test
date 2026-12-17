"""Unit tests for the inline keyboard generators (stage 1)."""

from bot.keyboards import (
    CANCEL_INPUT,
    DATES_PER_PAGE,
    EDITABLE_FIELDS,
    EDIT_DATE,
    EDIT_FIELD_PREFIX,
    EDIT_NAME,
    EDIT_PHONE,
    EDIT_SERVICE,
    EDIT_TIME,
    SLOTS_PER_ROW,
    START_BOOK,
    build_dates_keyboard,
    build_services_keyboard,
    build_slots_keyboard,
    cancel_keyboard,
    confirm_keyboard,
    dates_keyboard,
    main_menu_keyboard,
    services_keyboard,
    slots_keyboard,
)
from bot.repository import Service, build_default_repository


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


class TestConfirmKeyboardEditButtons:
    """Task #42: the confirmation card offers an edit button per field."""

    def test_confirm_cancel_row_is_kept_first(self):
        kb = confirm_keyboard()
        first_row = kb.inline_keyboard[0]
        assert [btn.text for btn in first_row] == ["Подтвердить", "Отменить"]
        assert [btn.callback_data for btn in first_row] == [
            "confirm:yes",
            "confirm:cancel",
        ]

    def test_every_editable_field_has_a_button(self):
        kb = confirm_keyboard()
        callbacks = _callbacks(kb)
        for edit_callback in EDITABLE_FIELDS:
            assert edit_callback in callbacks

    def test_edit_buttons_use_the_edit_prefix(self):
        kb = confirm_keyboard()
        edit_callbacks = [
            c for c in _callbacks(kb) if c.startswith(EDIT_FIELD_PREFIX)
        ]
        assert sorted(edit_callbacks) == sorted(EDITABLE_FIELDS)

    def test_edit_button_callbacks_match_the_fields(self):
        kb = confirm_keyboard()
        callbacks = _callbacks(kb)
        assert EDIT_SERVICE in callbacks
        assert EDIT_DATE in callbacks
        assert EDIT_TIME in callbacks
        assert EDIT_NAME in callbacks
        assert EDIT_PHONE in callbacks

    def test_edit_buttons_name_the_fields(self):
        kb = confirm_keyboard()
        texts = _texts(kb)
        assert any("Услуга" in t for t in texts)
        assert any("Дата" in t for t in texts)
        assert any("Время" in t for t in texts)
        assert any("Имя" in t for t in texts)
        assert any("Телефон" in t for t in texts)

    def test_layout_confirm_row_plus_two_edit_rows(self):
        kb = confirm_keyboard()
        # row 1: confirm/cancel, row 2: service/date/time, row 3: name/phone
        assert [len(row) for row in kb.inline_keyboard] == [2, 3, 2]


class TestMainMenuKeyboard:
    """Task #41: the main menu offers the primary action as a button."""

    def test_book_button_present(self):
        kb = main_menu_keyboard()
        assert any("Записаться" in t for t in _texts(kb))

    def test_book_button_callback_data(self):
        kb = main_menu_keyboard()
        assert kb.inline_keyboard[0][0].callback_data == START_BOOK

    def test_main_menu_has_single_row_with_one_button(self):
        kb = main_menu_keyboard()
        assert len(kb.inline_keyboard) == 1
        assert len(kb.inline_keyboard[0]) == 1
