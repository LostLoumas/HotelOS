import time

import pyotp

ISSUER = "HotelOS"
PERIOD = 30


def new_secret() -> str:
    return pyotp.random_base32()


def uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """Time step the code belongs to (allowing one step of clock drift), or None."""
    totp = pyotp.TOTP(secret)
    current = int((now or time.time()) // PERIOD)
    for step in (current, current - 1, current + 1):
        if pyotp.utils.strings_equal(totp.at(step * PERIOD), code):
            return step
    return None
