from apps.core.context import current

from .models import AuditLog

SENSITIVE = ("password", "secret", "token", "credential", "number", "otp", "code_hash")


def redact(value, key: str = ""):
    if key and any(word in key.lower() for word in SENSITIVE):
        return "[redacted]"
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def record(action: str, *, actor=None, hotel_id=None, obj=None, changes=None) -> AuditLog:
    context = current.get()
    return AuditLog.objects.create(
        action=action,
        actor=actor if actor and actor.is_authenticated else None,
        hotel_id=hotel_id,
        object_type=obj._meta.label_lower if obj else "",
        object_id=str(obj.pk) if obj else "",
        changes=redact(changes or {}),
        ip=context.ip,
        request_id=context.request_id,
    )


def diff(before: dict, after: dict) -> dict:
    return {
        key: {"from": before.get(key), "to": value}
        for key, value in after.items()
        if before.get(key) != value
    }
