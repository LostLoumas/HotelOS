"""Allocation of physical rooms. Every write happens in the caller's transaction."""

import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.db import connection, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Q
from django.utils import timezone

from apps.core.errors import DomainError
from apps.rooms.models import Room, RoomCategory

from .models import Hold, RoomAllocation

FAR = 365
_expiry_handlers: list[Callable[[list[RoomAllocation]], None]] = []


def on_expired(handler):
    """Lets higher layers react, in the same transaction, when allocations lapse."""
    _expiry_handlers.append(handler)
    return handler


def business_date(hotel) -> date:
    return timezone.now().astimezone(ZoneInfo(hotel.timezone or "UTC")).date()


def stay_range(check_in: date, check_out: date) -> DateRange:
    return DateRange(check_in, check_out, "[)")


def live(queryset):
    """Unreleased and unexpired."""
    return queryset.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()), released_at__isnull=True
    )


def lock_categories(category_ids) -> None:
    """Serialises allocation per category. Ordered, so two requests cannot deadlock."""
    list(
        RoomCategory.objects.select_for_update()
        .filter(id__in=category_ids)
        .order_by("id")
        .values_list("id", flat=True)
    )


def release_expired(category_ids=None) -> int:
    queryset = RoomAllocation.objects.filter(
        released_at__isnull=True, expires_at__lte=timezone.now()
    )
    if category_ids is not None:
        queryset = queryset.filter(room__category_id__in=category_ids)
    expired = list(queryset.select_for_update(of=("self",), skip_locked=True))
    if not expired:
        return 0
    RoomAllocation.objects.filter(id__in=[a.id for a in expired]).update(released_at=timezone.now())
    Hold.objects.filter(
        id__in=[a.hold_id for a in expired if a.hold_id], status=Hold.Status.ACTIVE
    ).update(status=Hold.Status.EXPIRED)
    for handler in _expiry_handlers:
        handler(expired)
    return len(expired)


# ---- placement ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Want:
    stay: DateRange
    preferred_room: object = None


def _free(busy, stay) -> bool:
    return all(not (stay.lower < end and start < stay.upper) for start, end in busy)


def _gap(busy, stay) -> int:
    """Idle nights either side: the smaller, the less the calendar is fragmented."""
    before = max((end for _, end in busy if end <= stay.lower), default=None)
    after = min((start for start, _ in busy if start >= stay.upper), default=None)
    return ((stay.lower - before).days if before else FAR) + (
        (after - stay.upper).days if after else FAR
    )


def _place(occupancy: dict, stay, preferred=None):
    if preferred in occupancy and _free(occupancy[preferred], stay):
        choice = preferred
    else:
        candidates = [room for room, busy in occupancy.items() if _free(busy, stay)]
        if not candidates:
            return None
        choice = min(candidates, key=lambda room: _gap(occupancy[room], stay))
    occupancy[choice].append((stay.lower, stay.upper))
    return choice


def plan(category, hotel, wants: list[Want], blocked=()):
    """Find rooms for `wants`, keeping `blocked` (room id, stay) pairs free.

    Returns (room per want, {allocation id: new room}) or None. Existing guests are
    moved only when needed, and never if pinned, already arrived or a maintenance block.
    """
    today = business_date(hotel)
    rooms = list(
        Room.objects.filter(category=category, service_state=Room.ServiceState.IN_SERVICE)
        .order_by("number")
        .values_list("id", flat=True)
    )
    earliest = min([today, *(w.stay.lower for w in wants), *(s.lower for _, s in blocked)])
    existing = list(
        live(RoomAllocation.objects.filter(room_id__in=rooms)).filter(
            stay__overlap=DateRange(earliest, None)
        )
    )

    def movable(allocation):
        return (
            allocation.kind != RoomAllocation.Kind.BLOCK
            and not allocation.pinned
            and allocation.stay.lower > today
        )

    def hits_blocked(allocation):
        return any(
            allocation.room_id == room
            and allocation.stay.lower < stay.upper
            and stay.lower < allocation.stay.upper
            for room, stay in blocked
        )

    displaced = [a for a in existing if hits_blocked(a)]
    if not all(movable(a) for a in displaced):
        return None

    def base(keep):
        occupancy = {room: [] for room in rooms}
        for allocation in keep:
            occupancy[allocation.room_id].append((allocation.stay.lower, allocation.stay.upper))
        for room, stay in blocked:
            if room in occupancy:
                occupancy[room].append((stay.lower, stay.upper))
        return occupancy

    def attempt(moving):
        moving_ids = {a.id for a in moving}
        occupancy = base([a for a in existing if a.id not in moving_ids])
        queue = [(a.stay, a.room_id, "move", a) for a in moving]
        queue += [(w.stay, w.preferred_room, "new", i) for i, w in enumerate(wants)]
        queue.sort(key=lambda item: (item[0].lower, item[0].upper))
        placed, moves = [None] * len(wants), {}
        for stay, preferred, kind, ref in queue:
            room = _place(occupancy, stay, preferred)
            if room is None:
                return None
            if kind == "new":
                placed[ref] = room
            elif room != ref.room_id:
                moves[ref.id] = room
        return placed, moves

    # First move as little as possible; only then repack every movable stay.
    return attempt(displaced) or attempt([a for a in existing if movable(a)])


def apply_moves(moves: dict) -> None:
    if not moves:
        return
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS availability_no_overlap DEFERRED")
        for allocation_id, room_id in moves.items():
            RoomAllocation.objects.filter(id=allocation_id).update(
                room_id=room_id, updated_at=timezone.now()
            )
        cursor.execute("SET CONSTRAINTS availability_no_overlap IMMEDIATE")


@dataclass(frozen=True)
class Claim:
    category: object
    stay: DateRange
    source: dict  # {"hold": …} | {"reservation_room": …}
    preferred_room: object = None
    pinned: bool = False


def allocate(hotel, claims: list[Claim], kind: str, expires_at=None) -> list[RoomAllocation]:
    """All claims are satisfied or none. Requires an open transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("allocate() must run inside a transaction")
    category_ids = sorted({c.category.id for c in claims})
    lock_categories(category_ids)
    release_expired(category_ids)
    created: list = [None] * len(claims)
    for category_id in category_ids:
        indexes = [i for i, c in enumerate(claims) if c.category.id == category_id]
        category = claims[indexes[0]].category
        result = plan(
            category, hotel, [Want(claims[i].stay, claims[i].preferred_room) for i in indexes]
        )
        if result is None:
            raise DomainError(
                "no_availability", "No room is available for those dates.", status=409
            )
        placed, moves = result
        apply_moves(moves)
        for i, room_id in zip(indexes, placed, strict=True):
            claim = claims[i]
            created[i] = RoomAllocation.objects.create(
                hotel=hotel,
                room_id=room_id,
                stay=claim.stay,
                kind=kind,
                expires_at=expires_at,
                pinned=claim.pinned and room_id == claim.preferred_room,
                **claim.source,
            )
    return created


def release(queryset) -> int:
    return queryset.filter(released_at__isnull=True).update(
        released_at=timezone.now(), updated_at=timezone.now()
    )


def free_count(category, hotel, check_in: date, check_out: date) -> int:
    """Rooms sellable for the whole stay. Advisory: `allocate` decides."""
    stay = stay_range(check_in, check_out)
    rooms = Room.objects.filter(category=category, service_state=Room.ServiceState.IN_SERVICE)
    total = rooms.count()
    taken = [
        a.stay
        for a in live(RoomAllocation.objects.filter(room__in=rooms)).filter(stay__overlap=stay)
    ]
    night, busiest = check_in, 0
    while night < check_out:
        busiest = max(busiest, sum(1 for s in taken if s.lower <= night < s.upper))
        night += timedelta(days=1)
    free = total - busiest
    # Pinned and in-house stays can make nightly spare capacity unusable.
    if free > 0 and plan(category, hotel, [Want(stay)]) is None:
        return 0
    return max(free, 0)


# ---- temporary holds ------------------------------------------------------------------------


@transaction.atomic
def create_hold(hotel, requests: list[tuple]) -> tuple[Hold, str]:
    """`requests`: (category, check_in, check_out). The token is returned only here."""
    token = secrets.token_urlsafe(24)
    expires_at = timezone.now() + timedelta(minutes=hotel.settings.hold_minutes)
    hold = Hold.objects.create(
        hotel=hotel, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=expires_at
    )
    allocate(
        hotel,
        [Claim(cat, stay_range(a, b), {"hold": hold}) for cat, a, b in requests],
        RoomAllocation.Kind.HOLD,
        expires_at,
    )
    return hold, token


@transaction.atomic
def release_hold(hold: Hold, status=Hold.Status.RELEASED) -> None:
    release(hold.allocations.all())
    Hold.objects.filter(pk=hold.pk, status=Hold.Status.ACTIVE).update(status=status)
