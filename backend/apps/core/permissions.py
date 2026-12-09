from rest_framework.permissions import BasePermission

from .errors import DomainError

# Marker for endpoints that need a signed-in user but no particular permission code.
SIGNED_IN = "auth"


class HasPermission(BasePermission):
    """Checks `view.required_permissions`, a mapping of HTTP method to permission code.

    A method missing from the mapping is refused. Public views say so explicitly with
    `permission_classes = [AllowAny]`.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        method = "GET" if request.method in ("HEAD", "OPTIONS") else request.method
        required = getattr(view, "required_permissions", {}).get(method)
        if required is None:
            return False
        if required == SIGNED_IN:
            return True
        if user.must_set_up_2fa:
            raise DomainError(
                "two_factor_setup_required",
                "Set up two-factor authentication to continue.",
                status=403,
            )
        return required in user.permission_codes
