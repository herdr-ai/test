"""Unit tests for the inline keyboard generators (stage 1)."""

from bot.keyboards import (
    DATES_PER_PAGE,
    SLOTS_PER_ROW,
    build_dates_keyboard,
    build_services_keyboard,
    build_slots_keyboard,
    dates_keyboard,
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
        # 3 dates, 2 per page -> first page + a "next" button
        assert _callbacks(kb) == [
            "date:2026-01-10",
            "date:2026-01-11",
            "dates_page:1",
        ]


class TestSlotsKeyboard:
    def test_callback_data_contains_time(self):
        kb = slots_keyboard(["10:00", "12:00"])
        assert "time:10:00" in _callbacks(kb)
        assert "time:12:00" in _callbacks(kb)

    def test_rows_of_three(self):
        kb = slots_keyboard(["10:00", "11:00", "12:00", "13:00"])
        assert [len(row) for row in kb.inline_keyboard] == [SLOTS_PER_ROW, 1]

    def test_empty_slots(self):
        assert slots_keyboard([]).inline_keyboard == []

    def test_build_from_repository(self):
        repo = build_default_repository()
        kb = build_slots_keyboard(repo, "2026-01-11")
        assert "time:18:00" in _callbacks(kb)
        assert len(_callbacks(kb)) == 4
