from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CURRENCY_CHOICES = [("EUR", "Euro"), ("AOA", "Kwanza")]
CURRENCIES = frozenset(code for code, _ in CURRENCY_CHOICES)
CENT = Decimal("0.01")


class CurrencyMismatch(ValueError):
    pass


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self):
        if isinstance(self.amount, float):
            raise TypeError("Money cannot be built from a float")
        if self.currency not in CURRENCIES:
            raise ValueError(f"Unsupported currency: {self.currency}")
        object.__setattr__(
            self, "amount", Decimal(self.amount).quantize(CENT, rounding=ROUND_HALF_UP)
        )

    def _same(self, other: "Money") -> None:
        if not isinstance(other, Money):
            raise TypeError("Money can only be combined with Money")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"{self.currency} and {other.currency} cannot be combined")

    def __add__(self, other):
        self._same(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other):
        self._same(other)
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor):
        if isinstance(factor, float):
            raise TypeError("Money cannot be multiplied by a float")
        return Money(self.amount * Decimal(factor), self.currency)

    def __lt__(self, other):
        self._same(other)
        return self.amount < other.amount

    def as_dict(self) -> dict[str, str]:
        return {"amount": f"{self.amount:.2f}", "currency": self.currency}
