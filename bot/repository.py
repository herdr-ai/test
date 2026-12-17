"""Repository with services, free time slots and saved bookings (stage 3)."""

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Service:
    """A bookable service with a price."""

    id: str
    title: str
    price: int


@dataclass(frozen=True)
class Booking:
    """A finalized booking record.

    ``status`` is ``"pending"`` while the booking is being composed and
    ``"confirmed"`` once the client has confirmed it (task #36).
    ``user_id`` identifies the client the booking belongs to so the
    personal bookings list (``get_user_bookings``, task #44) can be built.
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


class BookingRepository:
    """In-memory repository with services, slots and saved bookings."""

    def __init__(self) -> None:
        self._services: Dict[str, Service] = {}
        self._slots: Dict[str, List[str]] = {}
        self._bookings: List[Booking] = []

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
    def save_booking(self, booking: Booking) -> None:
        self._bookings.append(booking)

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
