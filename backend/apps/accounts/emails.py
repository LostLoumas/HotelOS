from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.core import outbox

from .models import User

TEXT = {
    ("invite", "pt"): (
        "A sua conta HotelOS",
        "Olá {name},\n\nFoi criada uma conta para si. Defina a sua palavra-passe:\n{link}\n\n"
        "A ligação é válida durante 24 horas.",
    ),
    ("invite", "en"): (
        "Your HotelOS account",
        "Hello {name},\n\nAn account was created for you. Set your password:\n{link}\n\n"
        "The link is valid for 24 hours.",
    ),
    ("reset", "pt"): (
        "Redefinir a palavra-passe",
        "Olá {name},\n\nPara definir uma nova palavra-passe:\n{link}\n\n"
        "Se não fez este pedido, ignore esta mensagem.",
    ),
    ("reset", "en"): (
        "Reset your password",
        "Hello {name},\n\nTo set a new password:\n{link}\n\n"
        "If you did not ask for this, ignore this message.",
    ),
}


@outbox.handler("accounts.password_link")
def send_password_link(payload: dict) -> None:
    user = User.objects.filter(id=payload["user_id"], is_active=True).first()
    if not user:
        return
    # The token is generated here so that it is never stored in the outbox.
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    # In the fragment, so the token does not reach web server logs.
    link = f"{settings.FRONTEND_URL}/{user.preferred_locale}/reset-password#uid={uid}&token={token}"
    language = "en" if user.preferred_locale == "en" else "pt"
    subject, body = TEXT[(payload["kind"], language)]
    send_mail(subject, body.format(name=user.full_name, link=link), None, [user.email])
