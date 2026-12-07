# 7. Payment integration architecture

## 7.1 Separation

Reservations create charges on a **folio**. Payments settle a folio. Booking code never imports a
gateway; it reacts to `payment.succeeded`, `payment.failed` and `payment.expired` events.

```python
class PaymentProvider(Protocol):
    key: str
    def capabilities(self) -> Capabilities: ...   # methods, currencies, refunds, partial refunds
    def create_payment(self, intent: PaymentIntent) -> ProviderAction: ...
    def verify_webhook(self, headers: Mapping, body: bytes) -> VerifiedEvent: ...
    def fetch_status(self, provider_ref: str) -> ProviderStatus: ...
    def refund(self, provider_ref: str, amount: Money, key: str) -> RefundResult: ...
```

`ProviderAction` tells the UI what to do next: `redirect`, `embed_iframe`, `show_reference`,
`show_qr`, `wait_for_phone_approval` or `none`. Adding a gateway adds one adapter and no booking code.

## 7.2 Adapters

| Adapter | Methods | Status at Phase 4 |
|---|---|---|
| `fake` | all, with scripted outcomes | Built; only when `PAYMENTS_ALLOW_FAKE` is on (development and tests) |
| offline (no adapter) | cash, TPA, bank transfer | Working; staff record and confirm |
| `stripe` (PT, EUR) | card, MB WAY, Multibanco | Built on hosted Checkout; **not yet run against a Stripe account**. Confirm the merchant account is eligible for each method |
| `emis_gpo` (AO) | Multicaixa Express, QR | Not built; waits for the specification EMIS supplies during onboarding |

**Connecting Stripe.** In **Payments → Settings**, save the secret key and webhook signing secret
(test keys in test mode; the key prefix must match the mode). The page then shows the webhook address,
`/api/v1/webhooks/payments/stripe/{account}`. Register it in Stripe for these events:
`checkout.session.completed`, `checkout.session.async_payment_succeeded`,
`checkout.session.async_payment_failed`, `checkout.session.expired`, `refund.updated`, `refund.failed`.
Enable each payment method in the Stripe Dashboard. Multibanco is offered only for arrivals more than
8 days ahead, because its reference stays payable for 7 days.

Alternatives for Portugal if Stripe is not suitable: ifthenpay, Eupago or SIBS Gateway.

**EMIS.** Onboarding starts at the merchant's bank, and the gateway offers API and iFrame
integration. The iFrame route has a lighter certification (no security inspection of the merchant's
infrastructure), so it is the recommended first target. Credentials, endpoints, callback format,
signing, refund support and QR behaviour are **unknown until onboarding** and will not be guessed.
Until then, an Angolan hotel can run on bank transfer, TPA and cash.

## 7.3 Statuses

A single transaction cannot be "partially paid", so the seven statuses in the brief live at two levels.

| Level | Statuses |
|---|---|
| `payment` | pending, processing, paid, failed, expired, partially_refunded, refunded |
| `folio.payment_status` (computed) | pending, processing, partially_paid, paid, failed, partially_refunded, refunded |

Balance = charges − successful payments + successful refunds, always within one currency.

## 7.4 Webhooks

```mermaid
sequenceDiagram
  participant P as Provider
  participant A as API
  participant W as Worker
  P->>A: POST callback
  A->>A: verify signature on raw body
  A->>A: insert webhook_event (unique external id)
  A-->>P: 200 (also for a duplicate)
  A->>W: enqueue
  W->>P: fetch_status (confirm)
  W->>W: lock payment, apply transition once, emit event
```

- Invalid signatures are rejected, logged and alerted.
- State changes only move forward; an out-of-order event cannot turn `paid` back into `processing`.
- The amount and currency must match the payment, otherwise it is flagged and not applied.
- If a provider does not sign callbacks: unguessable callback URL, IP allow-list where available, and **always** confirm with the provider before changing state. If neither a signature nor a status query exists, the payment stays `processing` for staff to verify.
- A scheduled job queries providers about payments stuck in `pending` or `processing`.

## 7.5 Refunds, deposits and reconciliation

- Deposits are ordinary payments with `purpose=deposit`, driven by the rate plan's deposit policy.
- Refunds are separate rows, idempotent, capped at the amount paid, permission-checked and audited. Cash, TPA and transfer refunds are recorded manually with a reference.
- Reconciliation takes a pasted CSV (provider settlements or a bank export), matches by reference and amount, records fees, and lists exceptions. Currencies are never mixed in a batch.

## 7.6 Currency

A folio has one currency, enforced by composite foreign keys. Paying a EUR folio in AOA requires an
explicit conversion that records both amounts, the rate and the timestamp. Version 1 does not offer
this online.

## 7.7 Card data

Hosted fields or redirect only. HotelOS stores the provider reference; no card data.
