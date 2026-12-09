# 9. Development roadmap

Each phase ends with passing tests, updated docs and a demonstration for review.

| Phase | Delivers | Done when |
|---|---|---|
| **1. Foundation** | Repository, local stack, CI; `core`, `accounts`, `audit`, `hotels`, `localization`; auth, roles, permissions; setup wizard; dashboard shell; design tokens | An owner can sign in, run setup for PT or AO, create staff, and the interface switches between PT and EN; every matrix cell is tested |
| **2. Hotel core** | Rooms, photos, rates, policies, **tax and tourist-tax engine**, availability, holds, reservations, calendar | Concurrent booking tests show no double booking; quotes match hand-worked examples including tax |
| **3. Booking website** | Public pages, booking flow, manage-booking link, optional guest account, confirmation emails | A guest books end to end in PT and EN on mobile, using offline or fake payment |
| **4. Financial** | Folios, payments, webhooks, refunds, reconciliation, Stripe sandbox, EMIS (if specification received), fiscal adapters | Sandbox payments and test fiscal documents work end to end |
| **5. Operations** | Front desk, check-in and check-out, housekeeping, maintenance, services, guest-reporting export, GDPR tools | A full day (arrivals, charges, departures, cleaning) runs in the dashboard |
| **6. Analytics** | Dashboards, financial, occupancy and operational reports | Figures reconcile with the ledger, per currency |
| **7. Production** | Security review, load test, deployment, backups and restore drill, monitoring, user guides | Restore drill passed; go-live checklist green |

Two changes from the brief's ordering:

- The tax engine moves from Phase 4 to Phase 2, because prices cannot be correct without it.
- Folio charges are created in Phase 2; payments against them arrive in Phase 4.

Phase 2 notes: check-in and check-out arrive with the front desk (Phase 5), guest identity documents
with the GDPR tools (Phase 5), and public booking endpoints with the website (Phase 3). Holds exist in
the availability engine but have no public endpoint yet.

Phase 3 notes:

- No guest password accounts. A guest sees and cancels bookings through an emailed signed link,
  either for one booking (sent with the confirmation) or for all bookings under their email address.
- Payment is offline: pay at the hotel, or bank transfer confirmed by staff. A fake gateway was not
  needed and arrives with the payment adapters (Phase 4).
- Guests cannot change dates themselves; they cancel and book again, or contact the hotel.
- Every room in one online search has the same number of guests.
- Emails are plain text, in Portuguese or English. Production needs an email provider.
- Photos are still served by Django, in development only.
- Public rate limits are per visitor only behind a proxy that sets `X-Forwarded-For` (see README).
  Before launch (Phase 7), consider a bot check on holds and bookings: someone could otherwise hold
  rooms repeatedly, or send confirmation emails to an address that is not theirs.

Phase 4 notes:

- **Not yet met:** the Stripe adapter is tested against mocks and signature checks only. It needs a
  sandbox account, with each method enabled in the Stripe Dashboard, and an end-to-end run.
- No EMIS adapter: there is no specification yet. An Angolan hotel runs on bank transfer, TPA and cash.
- No certified invoicing provider. Staff issue invoices in their certified software and record the
  numbers, or use the test adapter in development. No SAF-T export or e-invoicing.
- A credit note always credits the whole invoice.
- Cancellation penalties are posted without tax, and deposits are not invoiced separately. The
  accountant must confirm how both are to be treated.
- Second approval for refunds is off until the hotel sets a limit per currency.
- Reconciliation takes a pasted CSV; provider settlements are not fetched.
- Money held on a cancelled booking is flagged for staff, who refund it by hand.
- Opening online booking now also requires invoicing to be set up.

Phase 5 notes:

- A guest cannot be moved to another room after check-in.
- Duplicate guest profiles cannot be merged, and consents and document scans are not stored.
- Arrival and departure emails and staff notifications are not built.
- The guest-register export is a spreadsheet of the fields on the
  [SIBA web form](https://siba.ssi.gov.pt/files/SIBA_Manual_de_Utilizador_v1.5.pdf). It is not an
  upload file for SIBA, and nothing is sent.
- Identity documents are deleted automatically only once the hotel sets a retention period. Guests
  are never anonymised automatically.
- Erasure keeps money records, invoices and the audit log.
- An adviser must confirm the period for answering a data request (30 days is assumed) and what each
  country's guest register requires.

Phase 6 notes:

- Figures are calculated from the bills and bookings when asked; there is no `stay_night` table.
- **Revenue** is charges without tax, dated by the night or day of service. Tourist tax is shown apart
  and is not revenue. A correction is dated like the charge it reverses, so a past period can change.
- **Occupancy** is nights sold (including confirmed future bookings) over rooms times nights, less
  maintenance blocks. Rooms added or removed later change past percentages, and "out of service"
  is only known from today on.
- **Balances** are as of now. Payments and balances of a group booking cannot be split by room type.
- Exports are CSV, made when requested. There is no PDF, scheduled report or currency conversion.
- The audit-log screen was added after Phase 7. Sign-in attempts with an unknown e-mail address
  belong to no hotel and are not listed. For guest records the log keeps the names of the fields
  filled in or changed, never the values. Reasons and notes that staff type on bookings and payments
  are kept as written, even after an erasure request.

Phase 7 notes:

- **Not yet met:** the restore drill and the production stack run only in CI, which has not run.
  The go-live checklist in [11-operations.md](11-operations.md) is open.
- One server with Docker Compose. No hosting provider is chosen and nothing is deployed.
- Nightly backups only; no continuous archiving and no automatic off-site copy.
- The security review was a code review, not a penetration test.

Security controls are built in from Phase 1. Phase 7 reviews them rather than adding them.

## Phase 1 work breakdown

1. Monorepo, linting, formatting, type checks, CI, `.env.example`, local PostgreSQL and Redis.
2. `core`: money type, base model, problem-details errors, outbox, idempotency.
3. `audit`: append-only log and trigger.
4. `accounts`: custom user, JWT cookies, refresh rotation, sessions, password reset, rate limits, TOTP.
5. `accounts`: permissions, seeded roles, DRF permission class, matrix-driven tests.
6. `hotels` and `localization`: country profiles, setup, settings, NIF validation, exchange rates.
7. Database design: migrations for the Phase 1 tables.
8. Frontend: Next.js, i18n (`pt-PT`, `pt-AO`, `en`), design system, login, setup wizard, user management.

## Start now (external lead times)

| Item | Why now |
|---|---|
| Choose the first country | Decides which integrations are built first |
| Angola: open GPO onboarding with the merchant bank | Certification time is outside our control |
| Portugal: create the payment processor account | Business verification takes time |
| Choose a certified invoicing provider and get test access | Needed for Phase 4 |
| Accountant review of tax and tourist-tax rates | Needed to go live |
| Hotel photography, texts and policies in PT and EN | Needed for Phase 3 |
| Domain, email sending domain, hosting region | Needed for Phases 3 and 7 |
