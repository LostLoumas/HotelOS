import logging

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from rest_framework import exceptions
from rest_framework.response import Response

CONTENT_TYPE = "application/problem+json"
logger = logging.getLogger(__name__)


class DomainError(Exception):
    """A business rule refused the request. `code` is stable and translated by the client."""

    def __init__(self, code: str, detail: str = "", status: int = 400, errors=None):
        super().__init__(detail or code)
        self.code, self.detail, self.status, self.errors = code, detail or code, status, errors


def _body(status, code, detail, errors=None):
    body = {"type": "about:blank", "status": status, "code": code, "detail": detail}
    if errors:
        body["errors"] = errors
    return body


def _flatten(detail, prefix=""):
    if isinstance(detail, dict):
        result = {}
        for key, value in detail.items():
            result.update(_flatten(value, f"{prefix}.{key}" if prefix else str(key)))
        return result
    if isinstance(detail, list):
        return {prefix or "non_field_errors": [str(item) for item in detail]}
    return {prefix or "non_field_errors": [str(detail)]}


def problem_exception_handler(exc, context):
    # Imported here: rest_framework.views loads settings that point back to this module.
    from rest_framework.views import set_rollback

    headers = {}
    if isinstance(exc, ProtectedError):
        exc = DomainError("in_use", "Other records depend on this one.", status=409)
    elif isinstance(exc, IntegrityError):
        # A database constraint (uniqueness, overlap) refused the write.
        logger.info("Integrity error: %s", exc)
        exc = DomainError("conflict", "This conflicts with an existing record.", status=409)
    if isinstance(exc, DomainError):
        body = _body(exc.status, exc.code, exc.detail, exc.errors)
    else:
        if isinstance(exc, Http404):
            exc = exceptions.NotFound()
        elif isinstance(exc, PermissionDenied):
            exc = exceptions.PermissionDenied()
        if not isinstance(exc, exceptions.APIException):
            return None
        if isinstance(exc, exceptions.ValidationError):
            body = _body(400, "validation_error", "Invalid input.", _flatten(exc.detail))
        else:
            codes = exc.get_codes()
            code = codes if isinstance(codes, str) else "error"
            body = _body(exc.status_code, code, str(exc.detail))
        if getattr(exc, "wait", None):
            headers["Retry-After"] = str(int(exc.wait))
        if getattr(exc, "auth_header", None):
            headers["WWW-Authenticate"] = exc.auth_header
    set_rollback()
    return Response(body, status=body["status"], headers=headers, content_type=CONTENT_TYPE)


def csrf_failure(request, reason=""):
    return JsonResponse(
        _body(403, "csrf_failed", "CSRF check failed."), status=403, content_type=CONTENT_TYPE
    )
