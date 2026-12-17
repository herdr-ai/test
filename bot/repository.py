"""Repository with services, free time slots and saved bookings (stage 3)."""

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional

#: Status of a booking that its owner has cancelled (task #45).
CANCELLED_STATUS = "cancelled"


@dataclass(frozen=True)
class Service:
    """A bookable service with a price."""

    id: str
    title: str
    price: int


@dataclass(frozen=True)
class Booking:
    """A finalized booking record.

    ``status`` is ``"pending"`` while the booking is being composed,
    ``"confirmed"`` once the client has confirmed it (task #36) and
    ``"cancelled"`` after the owner has cancelled it (task #45).
    ``user_id`` identifies the client the booking belongs to so the
    personal bookings list (``get_user_bookings``, task #44) can be built.
    ``booking_id`` is the identifier assigned by the repository when the
    booking is saved (``save_booking``, task #45); it is excluded from
    equality so booking records keep comparing by their content.
    """

    service_id: str
    service_title: str
    price: int
    date: str
    time: str
    name: str
    phone: str
    user_id: Optional[int] = None
    status: str = "pending"
    booking_id: Optional[int] = field(default=None, compare=False)


class BookingRepository:
    """In-memory repository with services, slots and saved bookings."""

    def __init__(self) -> None:
        self._services: Dict[str, Service] = {}
        self._slots: Dict[str, List[str]] = {}
        self._bookings: List[Booking] = []
        self._next_booking_id: int = 1

    # -- services -----------------------------------------------------------
    def add_service(self, service: Service) -> None:
        self._services[service.id] = service

    def get_services(self) -> List[Service]:
        return list(self._services.values())

    def get_service(self, service_id: str) -> Optional[Service]:
        return self._services.get(service_id)

    # -- slots ----------------------------------------------------------------
    def add_slot(self, date: str, time: str) -> None:
        self._slots.setdefault(date, [])
        if time not in self._slots[date]:
            self._slots[date].append(time)

    def get_dates(self) -> List[str]:
        """Dates that have at least one free slot, sorted ascending."""
        return sorted(self._slots.keys())

    def get_slots(self, date: str) -> List[str]:
        """Free time slots for the given date (empty list if none)."""
        return list(self._slots.get(date, []))

    # -- bookings ---------------------------------------------------------------
    def save_booking(self, booking: Booking) -> int:
        """Save the booking and return its unique ``booking_id`` (task #45).

        The stored record is a copy of ``booking`` carrying the assigned
        ``booking_id``; the id is what the cancel buttons (task #45) and
        :meth:`cancel_booking` use to address the record.
        """
        booking_id = self._next_booking_id
        self._next_booking_id += 1
        self._bookings.append(replace(booking, booking_id=booking_id))
        return booking_id

    def get_bookings(self) -> List[Booking]:
        return list(self._bookings)

    # -- user bookings (task #44) ------------------------------------------------
    def get_user_bookings(self, user_id: int) -> List[Booking]:
        """Active bookings of the given user, oldest first.

        A booking counts as active while its status is ``"confirmed"``;
        bookings of other users and non-active records are excluded.
        Returns an empty list when the user has no bookings.
        """
        return [
            booking
            for booking in self._bookings
            if booking.user_id == user_id and booking.status == "confirmed"
        ]

    # -- counting user bookings (task #47) ---------------------------------------
    def count_user_bookings(self, user_id: int) -> int:
        """Number of active bookings of the given user (task #47).

        A booking counts as active under the same rule as
        :meth:`get_user_bookings`: its status is ``"confirmed"``.
        Bookings of other users and non-active records are not counted.
        Returns ``0`` when the user has no bookings.
        """
        return len(self.get_user_bookings(user_id))

    # -- cancelling bookings (task #45) -----------------------------------------
    def cancel_booking(self, booking_id: int, user_id: int) -> bool:
        """Cancel the user's active booking, returning the result (task #45).

        The booking is switched to ``"cancelled"`` only when ``booking_id``
        and ``user_id`` both match a stored booking whose status is still
        ``"confirmed"`` (an active booking, as in ``get_user_bookings``).
        Returns ``True`` when the status was changed and ``False`` when
        nothing matched (unknown id, somebody else's booking or an
        inactive record); stored records are left untouched then.
        """
        for index, booking in enumerate(self._bookings):
            if (
                booking.booking_id == booking_id
                and booking.user_id == user_id
                and booking.status == "confirmed"
            ):
                self._bookings[index] = replace(booking, status=CANCELLED_STATUS)
                return True
        return False


def build_default_repository() -> BookingRepository:
    """Repository pre-filled with demo data for local runs and tests."""
    repo = BookingRepository()
    repo.add_service(Service("haircut", "Стрижка", 1500))
    repo.add_service(Service("beard", "Бритьё бороды", 800))
    repo.add_service(Service("coloring", "Окрашивание", 3500))

    for date in ("2026-01-10", "2026-01-11", "2026-01-12"):
        repo.add_slot(date, "10:00")
        repo.add_slot(date, "12:00")
        repo.add_slot(date, "15:00")
    repo.add_slot("2026-01-11", "18:00")
    return repo
