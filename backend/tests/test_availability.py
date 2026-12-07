from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.availability import services as availability
from apps.availability.models import Hold, RoomAllocation
from apps.core.errors import DomainError
from apps.maintenance import services as maintenance
from apps.maintenance.models import MaintenanceRequest
from apps.reservations import services as reservations
from apps.reservations.models import Reservation

from .conftest import build_user
from .factories import World


def book(world, offset=0, nights=2, **extra):
    return reservations.create(world.hotel.id, world.booking(offset, nights, **extra), None)


def room_of(reservation):
    return RoomAllocation.objects.get(
        reservation_room__reservation=reservation, released_at__isnull=True
    ).room_id


def move(reservation, room, pinned=False):
    RoomAllocation.objects.filter(reservation_room__reservation=reservation).update(
        room=room, pinned=pinned
    )


def free(world, offset, nights):
    start = world.start + timedelta(offset)
    return availability.free_count(world.category, world.hotel, start, start + timedelta(nights))


def sold_out(function):
    with pytest.raises(DomainError) as error:
        function()
    return error.value.code


def request_for(world, room, user):
    return MaintenanceRequest.objects.create(
        hotel=world.hotel, room=room, title="Leak", reported_by=user
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("rooms", "attempts"), [(1, 20), (3, 24)])
def test_parallel_requests_never_oversell(rooms, attempts):
    world = World(rooms=rooms)

    def attempt(_):
        try:
            book(world)
            return "booked"
        except DomainError as error:
            return error.code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = Counter(pool.map(attempt, range(attempts)))
    assert outcomes == {"booked": rooms, "no_availability": attempts - rooms}
    assert Reservation.objects.count() == rooms
    taken = RoomAllocation.objects.filter(released_at__isnull=True).values_list("room", flat=True)
    assert len(set(taken)) == rooms


def test_database_itself_rejects_an_overlap(db):
    world = World(rooms=1)
    book(world)
    existing = RoomAllocation.objects.get()
    with pytest.raises(IntegrityError, match="availability_no_overlap"), transaction.atomic():
        RoomAllocation.objects.create(
            hotel=world.hotel,
            room=existing.room,
            stay=existing.stay,
            kind="booking",
            reservation_room=existing.reservation_room,
        )


def test_departure_day_can_be_sold_again(db):
    world = World(rooms=1)
    book(world, 0, 2)
    book(world, 2, 2)
    assert sold_out(lambda: book(world, 1, 1)) == "no_availability"


def test_fragmented_calendar_is_repacked(db):
    world = World(rooms=2)
    first, second = book(world, 0, 1), book(world, 1, 1)
    move(first, world.rooms[0])
    move(second, world.rooms[1])
    assert free(world, 0, 2) == 1
    long_stay = book(world, 0, 2)
    assert room_of(first) == room_of(second) != room_of(long_stay)


def test_pinned_stays_never_move(db):
    world = World(rooms=2)
    first, second = book(world, 0, 1), book(world, 1, 1)
    move(first, world.rooms[0], pinned=True)
    move(second, world.rooms[1], pinned=True)
    assert free(world, 0, 2) == 0
    assert sold_out(lambda: book(world, 0, 2)) == "no_availability"
    assert (room_of(first), room_of(second)) == (world.rooms[0].id, world.rooms[1].id)


def test_group_booking_is_all_or_nothing(db):
    world = World(rooms=2)
    data = world.booking()
    data["rooms"] = [world.room_request() for _ in range(3)]
    assert sold_out(lambda: reservations.create(world.hotel.id, data, None)) == "no_availability"
    assert not Reservation.objects.exists() and not RoomAllocation.objects.exists()


def test_hold_blocks_until_it_expires(db):
    world = World(rooms=1)
    end = world.start + timedelta(2)
    hold, token = availability.create_hold(world.hotel, [(world.category, world.start, end)])
    assert token not in hold.token_hash
    assert sold_out(lambda: book(world)) == "no_availability"
    past = timezone.now() - timedelta(seconds=1)
    RoomAllocation.objects.update(expires_at=past)
    book(world)  # releases the stale hold itself, without waiting for the scheduled job
    assert Hold.objects.get().status == "expired"


def test_unpaid_booking_is_cancelled_when_the_room_is_needed(db):
    world = World(rooms=1)
    due = timezone.now() + timedelta(days=1)
    unpaid = book(world, status="awaiting_payment", payment_due_at=due)
    assert not unpaid.folios.get().charges.exists()
    past = timezone.now() - timedelta(seconds=1)
    Reservation.objects.update(payment_due_at=past)
    RoomAllocation.objects.update(expires_at=past)
    book(world)
    unpaid.refresh_from_db()
    assert (unpaid.status, unpaid.cancel_reason) == ("cancelled", "expired")


def test_scheduled_expiry_and_confirmation(db):
    world = World(rooms=2)
    due = timezone.now() + timedelta(days=1)
    paid = book(world, status="awaiting_payment", payment_due_at=due)
    lapsed = book(world, status="pending")
    reservations.confirm(world.hotel.id, paid.id, None)
    Reservation.objects.filter(pk=lapsed.pk).update(payment_due_at=timezone.now())
    assert reservations.expire_unpaid() == 1
    assert RoomAllocation.objects.get(released_at__isnull=True).expires_at is None


def test_cancelling_leaves_a_maintenance_block_in_place(db):
    world = World(rooms=1)
    user = build_user(world.hotel, "manager")
    reservation = book(world, 0, 2)
    request = request_for(world, world.rooms[0], user)
    start = world.start + timedelta(2)
    maintenance.block_room(request, start, start + timedelta(3), user)
    reservations.cancel(world.hotel.id, reservation.id, user)
    assert free(world, 0, 2) == 1
    assert free(world, 2, 1) == 0


def test_block_moves_stays_that_can_move(db):
    world = World(rooms=2)
    user = build_user(world.hotel, "manager")
    reservation = book(world)
    original = world.rooms[0] if room_of(reservation) == world.rooms[0].id else world.rooms[1]
    request = request_for(world, original, user)
    maintenance.block_room(request, world.start, world.start + timedelta(2), user)
    assert room_of(reservation) != original.id
    maintenance.set_status(request, "resolved", user)
    assert free(world, 0, 2) == 1


def test_block_refuses_to_move_a_pinned_stay(db):
    world = World(rooms=2)
    user = build_user(world.hotel, "manager")
    reservation = book(world)
    move(reservation, world.rooms[0], pinned=True)
    request = request_for(world, world.rooms[0], user)

    def block():
        return maintenance.block_room(request, world.start, world.start + timedelta(1), user)

    assert sold_out(block) == "room_not_free"
    assert room_of(reservation) == world.rooms[0].id


def test_out_of_service_rooms_are_not_sold(db):
    world = World(rooms=1)
    world.rooms[0].service_state = "out_of_service"
    world.rooms[0].save()
    assert free(world, 0, 1) == 0
    assert sold_out(lambda: book(world)) == "no_availability"
