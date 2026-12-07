import hashlib
import json
from collections.abc import Callable
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .errors import DomainError
from .models import IdempotencyRecord

TTL = timedelta(hours=24)


def run_once(scope: str, key: str, request_data: dict, action: Callable[[], dict]) -> dict:
    """Run `action` once per (scope, key) and replay its response afterwards.

    The record is inserted before the action runs, so a concurrent duplicate blocks on the
    unique index until the first request commits or rolls back.
    """
    if not key:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header.")
    if len(key) > IdempotencyRecord._meta.get_field("key").max_length:
        raise DomainError("idempotency_key_required", "The Idempotency-Key is too long.")
    digest = hashlib.sha256(
        json.dumps(request_data, sort_keys=True, default=str).encode()
    ).hexdigest()
    with transaction.atomic():
        record, created = IdempotencyRecord.objects.select_for_update().get_or_create(
            scope=scope,
            key=key,
            defaults={"request_hash": digest, "expires_at": timezone.now() + TTL},
        )
        if not created:
            if record.request_hash != digest:
                raise DomainError(
                    "idempotency_key_reused", "Key used for a different request.", status=422
                )
            return record.response
        record.response = action()
        record.save(update_fields=["response", "updated_at"])
        return record.response
