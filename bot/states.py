"""FSM states of the client booking dialog (stage 1)."""

from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    """States of the booking flow.

    Full flow: choosing_service -> choosing_date -> choosing_time
    -> entering_name -> entering_phone -> confirming
    -> (booking confirmed/cancelled, state cleared).
    """

    choosing_service = State()
    choosing_date = State()
    choosing_time = State()
    entering_name = State()
    entering_phone = State()
    confirming = State()
