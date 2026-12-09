# 4. API endpoint specification

Base path `/api/v1`. An OpenAPI 3.1 document is generated from the code (drf-spectacular) and the
frontend client is generated from it.

## 4.1 Conventions

- **Auth:** cookie JWT for the web; `Authorization: Bearer` for other clients. CSRF token on unsafe cookie requests.
- **Errors:** RFC 9457 `application/problem+json` with a stable `code` and field errors. The frontend translates `code`.
- **Money:** `{"amount": "120.00", "currency": "EUR"}`. Dates `YYYY-MM-DD`; timestamps ISO 8601 UTC.
- **Lists:** cursor pagination, `?ordering=`, explicit filters.
- **Idempotency:** `Idempotency-Key` header required on booking, payment, refund and fiscal-document creation.
- **Concurrency:** reservation updates send `version`; a stale value returns `409`.
- **Locale:** `Accept-Language`, stored on the reservation at booking time.

In the tables, **Access** is a permission code from [05-permissions.md](05-permissions.md),
`public`, `auth` (any signed-in user) or `booking` (signed booking link or the owning guest account).

Configuration lists (rooms, rates, tax, services) are returned whole rather than paginated.

## 4.2 Authentication and users

| Method and path | Access | Purpose |
|---|---|---|
| `GET /auth/csrf` | public | Issue the CSRF cookie |
| `POST /auth/login`, `/auth/refresh` | public | Sign in, rotate tokens |
| `POST /auth/logout` | auth | Revoke session |
| `POST /auth/password/forgot`, `/auth/password/reset` | public | Reset password |
| `POST /auth/2fa/setup`, `/auth/2fa/verify` | auth | TOTP |
| `GET, PATCH /auth/me` | auth | Profile and effective permissions |
| `GET /auth/sessions`, `DELETE /auth/sessions/{id}` | auth | Own sessions |
| `GET, POST /users`, `GET, PATCH /users/{id}` | `accounts.manage` | Staff accounts (deactivate, never delete) |
| `POST /users/{id}/reset-2fa` | `accounts.manage` | Lost authentication device |
| `GET /roles` | `accounts.manage` | List roles |
| `POST /roles`, `PATCH /roles/{id}` | `roles.manage` | Role permissions |

## 4.3 Configuration

| Method and path | Access | Purpose |
|---|---|---|
| `GET /public/hotel` | public | Public profile, locales, currency, amenities, gallery |
| `GET /public/site` | public | Everything the public pages show about the hotel |
| `GET, PATCH /website`, `/website/photos`, `/website/testimonials`; `GET, POST /website/go-live` | `hotel.view` / `hotel.configure` | Website content, payment choices, opening online booking |
| `GET /setup/status`, `POST /setup` | `hotel.setup` | One-time wizard: country, profile |
| `GET, PATCH /hotel`, `/hotel/settings` | `hotel.view` / `hotel.configure` | Profile and settings |
| `GET /countries/{code}/profile` | `hotel.view` | Country defaults |
| `GET, POST /exchange-rates` | `finance.view` / `finance.configure` | Manual rates |
| `GET, POST, PATCH /tax/jurisdictions`, `/tax/categories`, `/tax/rates`, `/tax/tourist-rules` | `tax.view` / `tax.configure` | Effective-dated tax data |
| `POST /tax/rates/{id}/verify`, `/tax/tourist-rules/{id}/verify` | `tax.verify` | Accountant sign-off |

## 4.4 Rooms, rates and services

| Method and path | Access | Purpose |
|---|---|---|
| `GET /public/room-categories`, `/public/room-categories/{slug}` | public | Listings and detail |
| `GET /public/room-categories/{slug}/calendar` | public | Availability and price by day |
| `GET /public/services` | public | Bookable extras |
| `GET, POST /room-categories`, `/rooms`, `/amenities`; `GET, PATCH, DELETE …/{id}` | `rooms.view` / `rooms.manage` | Inventory |
| `POST /room-categories/{id}/photos`, `DELETE /photos/{id}` | `rooms.manage` | Photos |
| `GET, POST /rate-plans`, `/rate-rules`, `/occupancy-fees`, `/length-discounts`, `/promotions`, `/cancellation-policies`, `/deposit-policies`; `GET, PATCH, DELETE …/{id}` | `rates.view` / `rates.manage` | Pricing setup; plans and promotions are deactivated, not deleted |
| `GET, POST, PATCH /services` | `services.view` / `services.manage` | Hotel services |

## 4.5 Booking (public)

| Method and path | Access | Purpose |
|---|---|---|
| `GET /public/availability?check_in&check_out&adults&children_ages` | public | Room types with rooms left and prices |
| `POST /public/quotes` | public | Server-side price breakdown with expiry and payment choices |
| `POST /public/holds` | public | Hold the rooms of a quote; returns a hold token |
| `DELETE /public/holds/{token}` | public | Release |
| `POST /public/bookings` | public | Hold token + quote + guest + payment method → reference and booking token |
| `POST /public/booking-links` | public | Email a link to your bookings; always `202` |
| `GET /public/bookings`, `/public/bookings/{reference}` | booking | View |
| `POST /public/bookings/{reference}/cancel` | booking | Cancel, stating the fee that was shown |
| `POST /public/bookings/{reference}/payments` | booking | Pay deposit or balance; the server decides the amount |
| `GET /public/payments/{id}/status` | booking | Poll an asynchronous payment |
| `POST /public/fake-payments/{id}` | public (absent in production) | Test gateway only: choose the outcome |

The booking token travels in the `X-Booking-Token` header. The client never sends a price.
`POST /public/bookings` checks price and availability again in the transaction that creates the
reservation. Search, quotes, holds and bookings answer `booking_closed` until the hotel opens.

## 4.6 Reservations and front desk

| Method and path | Access | Purpose |
|---|---|---|
| `GET /reservations`, `/reservations/{id}` | `reservations.view` | Search by reference, guest, date, status, source |
| `POST /reservations` | `reservations.create` | Walk-in, phone, manual, group |
| `GET /availability`, `POST /quotes` | `reservations.view` / `reservations.create` | Free rooms and server-side prices for staff |
| `PATCH /reservation-rooms/{id}` | `reservations.modify` | Dates, occupancy, rooms (re-priced, new snapshot) |
| `POST /reservations/{id}/confirm` | `reservations.modify` | Manual confirmation |
| `POST /reservations/{id}/cancel` | `reservations.cancel` | Cancel with penalty; waiving it needs `reservations.override` |
| `POST /reservation-rooms/{id}/assign` | `frontdesk.operate` | Assign and pin a room |
| `POST /reservation-rooms/{id}/check-in`, `/check-out`, `/no-show` | `frontdesk.operate` | Arrival and departure |
| `POST /reservation-rooms/{id}/extend` | `reservations.modify` | Add nights to a stay in progress |
| `GET, POST /reservation-rooms/{id}/guests`, `DELETE .../guests/{guest}` | `guests.view` / `frontdesk.operate` | Who sleeps in the room |
| `GET /guest-register` | `guests.documents` | Foreign-guest spreadsheet (CSV) |
| `POST /reservations/{id}/notes` | `reservations.modify` | Internal notes |
| `GET /calendar?start&days` | `reservations.view` | Room-by-date grid |
| `GET /frontdesk/today` | `frontdesk.operate` | Arrivals, departures, in-house |

## 4.7 Guests

| Method and path | Access | Purpose |
|---|---|---|
| `GET /guests`, `/guests/{id}` | `guests.view` | CRM and history |
| `POST /guests`, `PATCH /guests/{id}` | `guests.manage` | Create, edit |
| `GET, POST /guests/{id}/documents` | `guests.documents` | Masked list, add |
| `POST /guests/{id}/documents/{doc}/reveal`, `DELETE /guests/{id}/documents/{doc}` | `guests.documents` | Full number (audited), delete |
| `GET, POST /data-requests` | `privacy.manage` | GDPR requests |
| `POST /data-requests/{id}/export`, `/anonymise`, `/resolve` | `privacy.manage` | Fulfil, close or refuse |

## 4.8 Payments and invoicing

| Method and path | Access | Purpose |
|---|---|---|
| `GET /folios/{id}` | `payments.view` | Charges, payments, balance |
| `POST /folios/{id}/charges` | `charges.post` | Add a service charge |
| `POST /folio-charges/{id}/reverse` | `charges.reverse` | Correction |
| `GET /payments`, `/payments/{id}`, `/refunds` | `payments.view` | History, and refunds awaiting approval |
| `POST /folios/{id}/payments` | `payments.take` | Cash, TPA, transfer, or start online payment |
| `POST /payments/{id}/confirm-offline` | `payments.confirm_offline` | Confirm a bank transfer |
| `POST /payments/{id}/resolve` | `payments.refund` | Close a payment flagged for attention |
| `POST /payments/{id}/refunds` | `payments.refund` | Request refund |
| `POST /refunds/{id}/approve` | `payments.refund_approve` | Approve above threshold |
| `GET /payment-providers`, `PATCH /payment-providers/{provider}` | `payments.configure` | Credentials are write-only |
| `GET, PATCH /payment-settings` | `finance.view` / `finance.configure` | Refund approval limit per currency |
| `GET, POST /reconciliations`, `GET /reconciliations/{id}`, `POST /reconciliations/{id}/match`, `GET /reconciliation-sources` | `payments.reconcile` | Reconciliation |
| `POST /webhooks/payments/{provider}/{account}` | public (signature verified) | Provider callbacks |
| `GET /fiscal-documents`, `/fiscal-documents/{id}` | `invoices.view` | Documents and history |
| `POST /folios/{id}/fiscal-documents` | `invoices.issue` | Issue through provider |
| `POST /fiscal-documents/{id}/credit-note` | `invoices.correct` | Correction |
| `POST /fiscal-documents/{id}/retry` | `invoices.issue` | Retry a failed issue |
| `POST /fiscal-documents/{id}/record`, `/discard` | `invoices.issue` | Record the number issued elsewhere, or drop an unissued document |
| `GET /fiscal/report` | `finance.view` | Tax by rate, tourist tax, series, uninvoiced charges; per currency |
| `GET /fiscal/exports/saft` | `invoices.export` | Export from the provider where supported |
| `GET, PATCH /fiscal/provider` | `invoices.configure` | Provider setup |

## 4.9 Operations, analytics and audit

| Method and path | Access | Purpose |
|---|---|---|
| `GET /housekeeping/tasks` | `housekeeping.view` | Own tasks, or all with `housekeeping.manage` |
| `POST /housekeeping/tasks`, `PATCH /housekeeping/tasks/{id}`, `POST /housekeeping/schedule` | `housekeeping.manage` | Create, assign, plan the day |
| `GET /housekeeping/rooms`, `/housekeeping/staff` | `housekeeping.view` / `housekeeping.manage` | Room board, assignable staff |
| `POST /housekeeping/tasks/{id}/status` | `housekeeping.work` | Progress |
| `POST /housekeeping/tasks/{id}/inspection` | `housekeeping.inspect` | Inspect |
| `GET, POST /maintenance/requests` | `maintenance.report` | Report and follow |
| `PATCH /maintenance/requests/{id}`, `GET /maintenance/staff` | `maintenance.work` | Progress and assignment |
| `POST /maintenance/requests/{id}/comments` | `maintenance.report` | Notes |
| `POST, DELETE /maintenance/requests/{id}/block` | `maintenance.block` | Block dates (refused if stays cannot be moved), or release |
| `GET /analytics/operations` | `analytics.operations` | Today's figures |
| `GET /analytics/activity` | `analytics.operations` | Arrivals, departures, cleaning and maintenance in a period |
| `GET /analytics/financial` | `analytics.financial` | Revenue, payments, balances, refunds; per currency |
| `GET /analytics/performance` | `analytics.operations` | Occupancy, length of stay, cancellations, sources; ADR and RevPAR need `analytics.financial` |
| `GET /analytics/export?report=charges\|payments\|reservations` | `reports.export` | CSV of the underlying rows, without guest names; audited |
| `GET /audit-logs?area=&actor=&object_type=&object_id=&date_from=&date_to=` | `audit.view` | Newest first, paged; dates are hotel-calendar days. Details of money entries need `payments.view`, of booking and guest entries `guests.view` |

Period endpoints need `start` and `end` (up to a year) and accept `currency`, `category`, `status`.
Money totals are returned per currency. Nothing is converted.

## 4.10 Language and platform

`GET /public/i18n/locales` lists enabled locales. Interface strings live in the frontend; translated
content is returned in the requested locale. `GET /health/live`, `/health/ready` and
`/health/jobs` (503 when background work is stuck) are public.
