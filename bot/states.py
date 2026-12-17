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

    Task #48: the ``editing_*`` substates are no longer reachable straight
    from the confirmation card. Pressing "Изменить" first moves the dialog
    to ``choosing_edit_field`` (the field selection menu), and only the
    field pressed there opens the matching ``editing_*`` substate.

    Task #57: the flow gains a master selection step between the service
    and the date: choosing_service -> choosing_master -> choosing_date.
    The client only sees the masters who provide the chosen service, and
    the picked ``master_id`` is kept in the FSM context until the booking
    is confirmed.
    """

    choosing_service = State()
    choosing_master = State()
    choosing_date = State()
    choosing_time = State()
    entering_name = State()
    entering_phone = State()
    confirming = State()

    # -- Field selection menu of the confirmation card (task #48) -----------
    choosing_edit_field = State()

    # -- Field editing from the confirmation card (task #42) ----------------
    editing_service = State()
    editing_date = State()
    editing_time = State()
    editing_name = State()
    editing_phone = State()


class MasterStates(StatesGroup):
    """States of the master schedule management dialog (task #56).

    Flow: /schedule -> choosing_master (pick the master) -> the dates view
    is driven by callbacks; pressing "добавить дату" moves to
    ``entering_date`` (a working date is typed), then to ``entering_time``
    (the first time slot of that date is typed) and back to the dates view.
    """

    choosing_master = State()
    entering_date = State()
    entering_time = State()
