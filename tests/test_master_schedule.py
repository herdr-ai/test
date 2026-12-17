"""Tests for task #56: masters, their schedules and the /schedule dialog.

Covers the repository side (master CRUD, master schedule CRUD, filtering
masters by service, ``master_id`` stored in bookings) and the handler side
(schedule management through commands and callbacks).
"""

import pytest

from bot.handlers import (
    cmd_back,
    cmd_schedule,
    on_add_master_date,
    on_add_master_slot,
    on_delete_master_slot,
    on_master_back_to_dates,
    on_master_back_to_masters,
    on_master_chosen,
    on_master_date_entered,
    on_master_date_view,
    on_master_time_entered,
    validate_master_date,
    validate_master_time,
)
from bot.keyboards import (
    MASTER_PREFIX,
    MSCHED_ADD_DATE,
    MSCHED_ADD_SLOT_PREFIX,
    MSCHED_BACK_TO_DATES,
    MSCHED_BACK_TO_MASTERS,
    MSCHED_DATE_PREFIX,
    MSCHED_DEL_SLOT_PREFIX,
    build_master_date_keyboard,
    build_master_dates_keyboard,
    build_masters_keyboard,
    master_date_keyboard,
    master_dates_keyboard,
    masters_keyboard,
)
from bot.repository import (
    Booking,
    BookingRepository,
    Master,
    build_default_repository,
)
from bot.states import MasterStates
from tests.conftest import current_state, make_callback, make_message


def _master(
    master_id: str = "ivan", name: str = "Иван", services=("haircut", "beard")
) -> Master:
    return Master(id=master_id, name=name, service_ids=tuple(services))


def _booking(master_id=None, user_id: int = 42) -> Booking:
    return Booking(
        service_id="haircut",
        service_title="Стрижка",
        price=1500,
        date="2026-01-10",
        time="10:00",
        name="Иван",
        phone="+79991234567",
        user_id=user_id,
        status="confirmed",
        master_id=master_id,
    )


def _callbacks(keyboard):
    return [btn.callback_data for row in keyboard.inline_keyboard for btn in row]


# -- validators ---------------------------------------------------------------


class TestValidators:
    def test_valid_dates(self):
        assert validate_master_date("2026-02-01") == "2026-02-01"
        assert validate_master_date(" 2026-12-31 ") == "2026-12-31"

    @pytest.mark.parametrize(
        "raw", ["2026-13-01", "2026-02-30", "не дата", "", "2026-2-1", "20260201"]
    )
    def test_invalid_dates(self, raw):
        assert validate_master_date(raw) is None

    def test_valid_times_are_normalized(self):
        assert validate_master_time("10:00") == "10:00"
        assert validate_master_time("9:05") == "09:05"
        assert validate_master_time("23:59") == "23:59"

    @pytest.mark.parametrize("raw", ["24:00", "10:60", "1000", "ab:cd", ""])
    def test_invalid_times(self, raw):
        assert validate_master_time(raw) is None


# -- repository: masters -------------------------------------------------------


class TestMastersRepository:
    def test_add_and_get_master(self):
        repo = BookingRepository()
        repo.add_master(_master())

        assert repo.get_master("ivan") == _master()
        assert repo.get_masters() == [_master()]

    def test_unknown_master_is_none(self):
        assert BookingRepository().get_master("nope") is None
        assert BookingRepository().get_masters() == []

    def test_remove_master(self):
        repo = BookingRepository()
        repo.add_master(_master())

        assert repo.remove_master("ivan") is True
        assert repo.get_masters() == []
        assert repo.remove_master("ivan") is False

    def test_remove_master_drops_schedule(self):
        repo = BookingRepository()
        repo.add_master(_master())
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        repo.remove_master("ivan")

        assert repo.get_master_schedule("ivan") == {}
        assert repo.get_master_dates("ivan") == []

    def test_filter_masters_by_service(self):
        repo = BookingRepository()
        repo.add_master(_master("ivan", "Иван", ("haircut", "beard")))
        repo.add_master(_master("semen", "Семён", ("haircut", "coloring")))
        repo.add_master(_master("olesya", "Олеся", ("coloring",)))

        assert [m.id for m in repo.get_masters_by_service("haircut")] == [
            "ivan",
            "semen",
        ]
        assert [m.id for m in repo.get_masters_by_service("coloring")] == [
            "semen",
            "olesya",
        ]

    def test_filter_by_unknown_service_is_empty(self):
        repo = BookingRepository()
        repo.add_master(_master())

        assert repo.get_masters_by_service("nail") == []

    def test_default_repository_has_masters(self):
        repo = build_default_repository()

        assert {m.id for m in repo.get_masters()} == {"ivan", "semen"}
        assert [m.id for m in repo.get_masters_by_service("beard")] == ["ivan"]


# -- repository: master schedule CRUD ------------------------------------------


class TestMasterScheduleCrud:
    def _repo(self) -> BookingRepository:
        repo = BookingRepository()
        repo.add_master(_master())
        return repo

    def test_add_master_date(self):
        repo = self._repo()

        assert repo.add_master_date("ivan", "2026-02-01") is True
        assert repo.add_master_date("ivan", "2026-02-01") is False  # duplicate
        assert repo.add_master_date("ghost", "2026-02-01") is False  # unknown

    def test_add_master_slot_creates_the_date(self):
        repo = self._repo()

        assert repo.add_master_slot("ivan", "2026-02-01", "10:00") is True
        assert repo.get_master_dates("ivan") == ["2026-02-01"]
        assert repo.get_master_slots("ivan", "2026-02-01") == ["10:00"]

    def test_add_duplicate_or_unknown_slot_is_rejected(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        assert repo.add_master_slot("ivan", "2026-02-01", "10:00") is False
        assert repo.add_master_slot("ghost", "2026-02-01", "11:00") is False
        assert repo.get_master_slots("ivan", "2026-02-01") == ["10:00"]

    def test_slots_are_kept_sorted(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "15:00")
        repo.add_master_slot("ivan", "2026-02-01", "09:00")

        assert repo.get_master_slots("ivan", "2026-02-01") == ["09:00", "15:00"]

    def test_remove_master_slot(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "10:00")
        repo.add_master_slot("ivan", "2026-02-01", "12:00")

        assert repo.remove_master_slot("ivan", "2026-02-01", "10:00") is True
        assert repo.get_master_slots("ivan", "2026-02-01") == ["12:00"]
        assert repo.remove_master_slot("ivan", "2026-02-01", "10:00") is False
        assert repo.remove_master_slot("ivan", "2026-09-09", "10:00") is False

    def test_removing_last_slot_drops_the_date(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        assert repo.remove_master_slot("ivan", "2026-02-01", "10:00") is True
        assert repo.get_master_dates("ivan") == []

    def test_get_master_schedule_is_a_copy(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        schedule = repo.get_master_schedule("ivan")
        schedule["2026-02-01"].append("99:99")
        schedule["2026-03-03"] = []

        assert repo.get_master_schedule("ivan") == {"2026-02-01": ["10:00"]}

    def test_clear_master_schedule(self):
        repo = self._repo()
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        repo.clear_master_schedule("ivan")

        assert repo.get_master_schedule("ivan") == {}
        assert repo.get_master("ivan") is not None  # the master stays

    def test_schedules_of_different_masters_are_independent(self):
        repo = BookingRepository()
        repo.add_master(_master("ivan"))
        repo.add_master(_master("semen", "Семён"))
        repo.add_master_slot("ivan", "2026-02-01", "10:00")

        assert repo.get_master_slots("semen", "2026-02-01") == []
        assert repo.get_master_slots("ivan", "2026-02-01") == ["10:00"]


# -- repository: booking with master_id -----------------------------------------


class TestBookingMasterId:
    def test_master_id_defaults_to_none(self):
        assert _booking().master_id is None

    def test_save_booking_preserves_master_id(self):
        repo = BookingRepository()
        booking_id = repo.save_booking(_booking(master_id="ivan"))

        stored = [b for b in repo.get_bookings() if b.booking_id == booking_id]
        assert stored[0].master_id == "ivan"

    def test_master_tied_booking_is_listed_for_the_user(self):
        repo = BookingRepository()
        repo.save_booking(_booking(master_id="semen", user_id=7))

        bookings = repo.get_user_bookings(7)
        assert len(bookings) == 1
        assert bookings[0].master_id == "semen"

    def test_bookings_without_master_keep_working(self):
        repo = BookingRepository()
        repo.save_booking(_booking(user_id=42))
        repo.save_booking(_booking(user_id=42, master_id="ivan"))

        assert repo.count_user_bookings(42) == 2
        assert [b.master_id for b in repo.get_user_bookings(42)] == [None, "ivan"]


# -- keyboards -------------------------------------------------------------------


class TestMasterKeyboards:
    def test_masters_keyboard_has_one_button_per_master(self):
        kb = masters_keyboard([_master("ivan"), _master("semen", "Семён")])

        assert _callbacks(kb) == [
            f"{MASTER_PREFIX}ivan",
            f"{MASTER_PREFIX}semen",
        ]
        assert [btn.text for row in kb.inline_keyboard for btn in row] == [
            "Иван",
            "Семён",
        ]

    def test_master_dates_keyboard(self):
        repo = build_default_repository()
        kb = master_dates_keyboard(repo, "ivan")
        callbacks = _callbacks(kb)

        assert f"{MSCHED_DATE_PREFIX}2026-01-10" in callbacks
        assert f"{MSCHED_DATE_PREFIX}2026-01-11" in callbacks
        assert MSCHED_ADD_DATE in callbacks
        assert MSCHED_BACK_TO_MASTERS in callbacks

    def test_master_date_keyboard_slot_delete_callbacks(self):
        repo = build_default_repository()
        kb = master_date_keyboard(repo, "ivan", "2026-01-10")
        callbacks = _callbacks(kb)

        assert f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:10:00" in callbacks
        assert f"{MSCHED_ADD_SLOT_PREFIX}2026-01-10" in callbacks
        assert MSCHED_BACK_TO_DATES in callbacks

    def test_builders_use_the_repository(self):
        repo = build_default_repository()

        assert _callbacks(build_masters_keyboard(repo))
        assert _callbacks(build_master_dates_keyboard(repo, "ivan"))
        assert _callbacks(build_master_date_keyboard(repo, "ivan", "2026-01-10"))


# -- handlers: the /schedule dialog ----------------------------------------------


class TestScheduleHandlers:
    async def _pick_master(self, bot, state, repo, master_id="ivan"):
        await cmd_schedule(
            message=make_message("/schedule", bot), state=state, repo=repo
        )
        assert await current_state(state) == MasterStates.choosing_master
        callback = make_callback(
            f"{MASTER_PREFIX}{master_id}", bot, make_message("(kb)", bot)
        )
        await on_master_chosen(callback=callback, state=state, repo=repo)
        return callback

    async def test_schedule_command_shows_masters(self, bot, state, repo):
        await cmd_schedule(
            message=make_message("/schedule", bot), state=state, repo=repo
        )

        assert await current_state(state) == MasterStates.choosing_master
        sent = bot.sent_messages()[-1]
        assert "мастера" in sent.text.lower()
        assert f"{MASTER_PREFIX}ivan" in str(sent.reply_markup)

    async def test_master_selection_opens_the_dates_view(self, bot, state, repo):
        await self._pick_master(bot, state, repo)

        assert await current_state(state) == MasterStates.choosing_master
        edited = bot.edited_messages()[-1]
        assert "Иван" in edited.text
        assert f"{MSCHED_DATE_PREFIX}2026-01-10" in str(edited.reply_markup)

    async def test_unknown_master_is_rejected(self, bot, state, repo):
        await cmd_schedule(
            message=make_message("/schedule", bot), state=state, repo=repo
        )
        callback = make_callback(
            f"{MASTER_PREFIX}ghost", bot, make_message("(kb)", bot)
        )
        await on_master_chosen(callback=callback, state=state, repo=repo)

        answered = bot.sent[-1]
        assert answered.show_alert is True
        assert await current_state(state) == MasterStates.choosing_master

    async def test_add_date_then_slot_flow(self, bot, state, repo):
        await self._pick_master(bot, state, repo)

        # "Добавить дату" asks for a date
        await on_add_master_date(
            callback=make_callback(MSCHED_ADD_DATE, bot, make_message("(kb)", bot)),
            state=state,
        )
        assert await current_state(state) == MasterStates.entering_date

        # an invalid date re-asks and stores nothing
        await on_master_date_entered(
            message=make_message("вчера", bot), state=state, repo=repo
        )
        assert await current_state(state) == MasterStates.entering_date
        assert repo.get_master_dates("ivan") == [
            "2026-01-10",
            "2026-01-11",
            "2026-01-12",
        ]

        # a valid date moves to the time step
        await on_master_date_entered(
            message=make_message("2026-02-01", bot), state=state, repo=repo
        )
        assert await current_state(state) == MasterStates.entering_time
        assert repo.get_master_dates("ivan") == [
            "2026-01-10",
            "2026-01-11",
            "2026-01-12",
            "2026-02-01",
        ]

        # an invalid time re-asks
        await on_master_time_entered(
            message=make_message("25:00", bot), state=state, repo=repo
        )
        assert await current_state(state) == MasterStates.entering_time

        # a valid slot is stored and the dialog returns to the dates view
        await on_master_time_entered(
            message=make_message("9:30", bot), state=state, repo=repo
        )
        assert await current_state(state) == MasterStates.choosing_master
        assert repo.get_master_slots("ivan", "2026-02-01") == ["09:30"]
        sent = bot.sent_messages()[-1]
        assert "09:30" in sent.text
        assert f"{MSCHED_DATE_PREFIX}2026-02-01" in str(sent.reply_markup)

    async def test_duplicate_date_is_rejected(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        await on_add_master_date(
            callback=make_callback(MSCHED_ADD_DATE, bot, make_message("(kb)", bot)),
            state=state,
        )
        await on_master_date_entered(
            message=make_message("2026-01-10", bot), state=state, repo=repo
        )

        # still on the date step, nothing added
        assert await current_state(state) == MasterStates.entering_date
        assert repo.get_master_dates("ivan") == [
            "2026-01-10",
            "2026-01-11",
            "2026-01-12",
        ]

    async def test_date_view_shows_slots_and_delete(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        callback = make_callback(
            f"{MSCHED_DATE_PREFIX}2026-01-10", bot, make_message("(kb)", bot)
        )
        await on_master_date_view(callback=callback, state=state, repo=repo)

        edited = bot.edited_messages()[-1]
        assert f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:10:00" in str(
            edited.reply_markup
        )

        # delete one slot: the view is re-rendered with the rest
        await on_delete_master_slot(
            callback=make_callback(
                f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:10:00",
                bot,
                make_message("(kb)", bot),
            ),
            state=state,
            repo=repo,
        )
        assert repo.get_master_slots("ivan", "2026-01-10") == ["14:00"]
        edited = bot.edited_messages()[-1]
        assert f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:14:00" in str(
            edited.reply_markup
        )

    async def test_deleting_the_last_slot_returns_to_dates(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        await on_delete_master_slot(
            callback=make_callback(
                f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:10:00",
                bot,
                make_message("(kb)", bot),
            ),
            state=state,
            repo=repo,
        )
        await on_delete_master_slot(
            callback=make_callback(
                f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:14:00",
                bot,
                make_message("(kb)", bot),
            ),
            state=state,
            repo=repo,
        )

        assert repo.get_master_dates("ivan") == ["2026-01-11", "2026-01-12"]
        edited = bot.edited_messages()[-1]
        assert "Расписание мастера" in edited.text
        assert MSCHED_ADD_DATE in str(edited.reply_markup)

    async def test_delete_unknown_slot_is_rejected(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        callback = make_callback(
            f"{MSCHED_DEL_SLOT_PREFIX}2026-01-10:23:59",
            bot,
            make_message("(kb)", bot),
        )
        await on_delete_master_slot(callback=callback, state=state, repo=repo)

        assert bot.sent[-1].show_alert is True
        assert repo.get_master_slots("ivan", "2026-01-10") == ["10:00", "14:00"]

    async def test_add_slot_via_callback(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        await on_add_master_slot(
            callback=make_callback(
                f"{MSCHED_ADD_SLOT_PREFIX}2026-01-11",
                bot,
                make_message("(kb)", bot),
            ),
            state=state,
            repo=repo,
        )
        assert await current_state(state) == MasterStates.entering_time

        await on_master_time_entered(
            message=make_message("18:45", bot), state=state, repo=repo
        )
        assert repo.get_master_slots("ivan", "2026-01-11") == [
            "10:00",
            "14:00",
            "18:45",
        ]
        assert await current_state(state) == MasterStates.choosing_master

    async def test_back_navigation(self, bot, state, repo):
        await self._pick_master(bot, state, repo)
        await on_master_back_to_masters(
            callback=make_callback(
                MSCHED_BACK_TO_MASTERS, bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        edited = bot.edited_messages()[-1]
        assert f"{MASTER_PREFIX}ivan" in str(edited.reply_markup)

        # the slots view "Назад" returns to the dates view
        await self._pick_master(bot, state, repo)
        await on_master_back_to_dates(
            callback=make_callback(
                MSCHED_BACK_TO_DATES, bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )
        edited = bot.edited_messages()[-1]
        assert MSCHED_ADD_DATE in str(edited.reply_markup)

    async def test_back_command_does_not_break_the_schedule_dialog(
        self, bot, state, repo
    ):
        await self._pick_master(bot, state, repo)
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == MasterStates.choosing_master
        assert "расписание" in bot.sent_messages()[-1].text.lower()

    async def test_help_lists_the_schedule_command(self):
        from bot.handlers import HELP_TEXT

        assert "/schedule" in HELP_TEXT