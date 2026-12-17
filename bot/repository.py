"""Repository with services, masters, free time slots and bookings (stage 3)."""

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

#: Status of a booking that its owner has cancelled (task #45).
CANCELLED_STATUS = "cancelled"


@dataclass(frozen=True)
class Service:
    """A bookable service with a price."""

    id: str
    title: str
    price: int


@dataclass(frozen=True)
class Master:
    """A master (barber) linked to the services he provides (task #56).

    ``service_ids`` lists the ids of the services the master performs, so
    masters can be filtered by a chosen service via
    :meth:`BookingRepository.get_masters_by_service`. The working schedule
    (dates and time slots) is stored separately per master, keyed by
    ``id``.
    """

    id: str
    name: str
    service_ids: Tuple[str, ...] = ()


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
    ``master_id`` (task #56) names the master the booking is made with;
    it is ``None`` for bookings not tied to a master. Since task #57 the
    booking flow always collects the master (filtered by the chosen
    service) and ``save_booking`` stores it with the record, so confirmed
    bookings carry ``master_id`` and the name can be resolved back through
    :meth:`BookingRepository.get_master_name` for the confirmation card
    and the personal bookings list.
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
    master_id: Optional[str] = None
    booking_id: Optional[int] = field(default=None, compare=False)


class BookingRepository:
    """In-memory repository with services, slots and saved bookings."""

    def __init__(self) -> None:
        self._services: Dict[str, Service] = {}
        self._slots: Dict[str, List[str]] = {}
        self._bookings: List[Booking] = []
        self._next_booking_id: int = 1
        # -- masters and their schedules (task #56) --------------------------
        self._masters: Dict[str, Master] = {}
        # master_id -> date -> sorted list of the master's time slots
        self._master_schedule: Dict[str, Dict[str, List[str]]] = {}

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

    # -- masters (task #56) ------------------------------------------------------
    def add_master(self, master: Master) -> None:
        """Add (or replace, by id) a master in the repository."""
        self._masters[master.id] = master

    def get_masters(self) -> List[Master]:
        """All registered masters, in insertion order."""
        return list(self._masters.values())

    def get_master(self, master_id: str) -> Optional[Master]:
        """The master with the given id, or ``None`` when unknown."""
        return self._masters.get(master_id)

    def get_master_name(self, master_id: Optional[str]) -> Optional[str]:
        """Name of the master with the given id, or ``None`` (task #57).

        Convenience reader used to render the master of a booking on the
        confirmation card and in the personal bookings list: ``None`` is
        returned for a missing id (booking not tied to a master) as well
        as for an unknown one.
        """
        if master_id is None:
            return None
        master = self._masters.get(master_id)
        return master.name if master is not None else None

    def get_masters_by_service(self, service_id: str) -> List[Master]:
        """Masters that provide the given service (task #56).

        A master matches when ``service_id`` is among his ``service_ids``.
        Returns an empty list for an unknown service or when no master
        provides it.
        """
        return [
            master
            for master in self._masters.values()
            if service_id in master.service_ids
        ]

    def remove_master(self, master_id: str) -> bool:
        """Remove the master together with his schedule (task #56).

        Returns ``True`` when the master existed and was removed, ``False``
        when the id is unknown; stored bookings are left untouched.
        """
        if master_id not in self._masters:
            return False
        del self._masters[master_id]
        self._master_schedule.pop(master_id, None)
        return True

    # -- master schedule CRUD (task #56) ---------------------------------------
    def add_master_date(self, master_id: str, date: str) -> bool:
        """Create an (initially empty) working date for the master.

        Returns ``True`` when the date was created, ``False`` when the
        master is unknown or the date already exists in his schedule.
        """
        if master_id not in self._masters:
            return False
        schedule = self._master_schedule.setdefault(master_id, {})
        if date in schedule:
            return False
        schedule[date] = []
        return True

    def add_master_slot(self, master_id: str, date: str, time: str) -> bool:
        """Add a time slot to the master's date (creating the date if needed).

        Returns ``True`` when a new slot was stored and ``False`` when the
        master is unknown or the slot is already in the schedule.
        """
        if master_id not in self._masters:
            return False
        slots = self._master_schedule.setdefault(master_id, {}).setdefault(date, [])
        if time in slots:
            return False
        slots.append(time)
        slots.sort()
        return True

    def remove_master_slot(self, master_id: str, date: str, time: str) -> bool:
        """Remove a time slot from the master's schedule (task #56).

        Returns ``True`` when the slot existed and was removed. The date
        entry itself is kept (it may still hold other slots); dates and
        masters with no slots at all are pruned automatically.
        """
        schedule = self._master_schedule.get(master_id)
        if not schedule or date not in schedule:
            return False
        if time not in schedule[date]:
            return False
        schedule[date].remove(time)
        if not schedule[date]:
            del schedule[date]
        if not schedule:
            del self._master_schedule[master_id]
        return True

    def get_master_dates(self, master_id: str) -> List[str]:
        """Working dates stored in the master's schedule, sorted ascending.

        Dates created by :meth:`add_master_date` are listed even while
        they have no slots yet, so they can be managed (a slot added or
        the date pruned by removing its last slot).
        """
        return sorted(self._master_schedule.get(master_id, {}).keys())

    def get_master_slots(self, master_id: str, date: str) -> List[str]:
        """The master's time slots for the date (empty list when none)."""
        return list(self._master_schedule.get(master_id, {}).get(date, []))

    def get_master_schedule(self, master_id: str) -> Dict[str, List[str]]:
        """Copy of the whole master schedule: ``{date: [slots]}``.

        Mutating the returned mapping does not affect the stored schedule.
        """
        schedule = self._master_schedule.get(master_id, {})
        return {date: list(slots) for date, slots in schedule.items()}

    def clear_master_schedule(self, master_id: str) -> None:
        """Drop every slot of the master, keeping the master itself."""
        self._master_schedule.pop(master_id, None)

    # -- bookings ---------------------------------------------------------------
    def save_booking(self, booking: Booking) -> int:
        """Save the booking and return its unique ``booking_id`` (task #45).

        The stored record is a copy of ``booking`` carrying the assigned
        ``booking_id``; the id is what the cancel buttons (task #45) and
        :meth:`cancel_booking` use to address the record. The ``master_id``
        collected on the master selection step (task #57) is part of the
        record and is preserved as-is, so reading the booking back yields
        the master it was made with.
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

    # -- demo masters and their schedules (task #56) -----------------------------
    repo.add_master(Master("ivan", "Иван", ("haircut", "beard")))
    repo.add_master(Master("semen", "Семён", ("haircut", "coloring")))
    for master_id in ("ivan", "semen"):
        for date in ("2026-01-10", "2026-01-11"):
            repo.add_master_slot(master_id, date, "10:00")
            repo.add_master_slot(master_id, date, "14:00")
    repo.add_master_slot("ivan", "2026-01-12", "18:00")
    return repo
