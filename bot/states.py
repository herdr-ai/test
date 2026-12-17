"""FSM states of the client booking dialog (stage 1)."""

from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    """States of the booking flow.

    Full flow: choosing_service -> choosing_date -> choosing_time
    -> entering_name -> entering_phone -> confirming
    -> (booking confirmed/cancelled, state cleared).

    Task #42: from ``confirming`` the client may roll back to any single
    field via the ``editing_*`` substates and return to ``confirming``
    with the updated data. The previously collected booking fields are
    kept in the FSM context during the edit (no rollback).
    """

    choosing_service = State()
    choosing_date = State()
    choosing_time = State()
    entering_name = State()
    entering_phone = State()
    confirming = State()

    # -- Field editing from the confirmation card (task #42) ----------------
    editing_service = State()
    editing_date = State()
    editing_time = State()
    editing_name = State()
    editing_phone = State()
