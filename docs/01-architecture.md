# 1. System architecture

## 1.1 Shape of the system

HotelOS is a **modular monolith**: one Django API, one Next.js web application, one PostgreSQL database.
One deployment serves one hotel.

```mermaid
flowchart LR
  G[Guest browser] --> W
  S[Staff browser] --> W
  W["Next.js<br/>public site + dashboard"] -->|"/api/v1 (same origin)"| A["Django + DRF"]
  A --> DB[(PostgreSQL)]
  A --> R[(Redis)]
  A --> O[(Object storage)]
  R --> C["Celery worker + beat"]
  C --> DB
  C --> E[Email provider]
  C --> P[Payment providers]
  C --> F[Certified invoicing provider]
  P -->|signed webhooks| A
  A --> P
```

| Component | Choice | Notes |
|---|---|---|
| Web | Next.js 16, React 19, TypeScript, Tailwind CSS 4 | One app, two route groups: `(site)` and `(dashboard)` |
| Web libraries | next-intl, React Hook Form, Zod 4, Motion (Framer Motion) | Motion is used on the public site only, apart from small state transitions |
| API | Python 3.13, Django 5.2 LTS, Django REST Framework | LTS release, supported to April 2028 |
| Database | PostgreSQL 17 or later, `btree_gist` extension | The extension is required by the booking constraint |
| Jobs | Celery + Redis | Email, hold expiry, webhooks, fiscal documents, retention |
| Files | S3-compatible object storage | Public bucket for photos, private bucket for documents and exports |
| Auth | JWT in `httpOnly` cookies | See 1.6 |

## 1.2 Repository layout

```
HotelOS/
├── backend/
│   ├── config/              settings (base, dev, test, prod), urls, celery
│   ├── apps/
│   │   ├── core/            money, base models, errors, outbox, idempotency
│   │   ├── accounts/  hotels/  localization/  rooms/  availability/
│   │   ├── reservations/  guests/  pricing/  payments/  invoicing/
│   │   ├── taxation/  housekeeping/  maintenance/  services/
│   │   └── notifications/  analytics/  audit/
│   └── tests/               cross-module and concurrency tests
├── frontend/
│   └── src/
│       ├── app/[locale]/(site)/        public website and booking flow
│       ├── app/[locale]/(dashboard)/   staff application
│       ├── components/ui/              shared design system
│       ├── lib/api/                    client generated from OpenAPI
│       └── messages/                   pt-PT.json, pt-AO.json, en.json
├── infra/                   compose file, Dockerfiles, backup scripts
└── docs/
```

`core` is added to the module list in the brief. It holds the primitives every module needs, so that
no business module becomes a dumping ground.

## 1.3 Module boundaries

Each app exposes `services.py` (writes), `selectors.py` (reads) and `events.py`. Other apps call
those; they do not write another app's tables. An import-linter contract enforces this in CI.

| Layer (may import only from layers below) | Modules |
|---|---|
| 5. Reporting | analytics |
| 4. Operations | housekeeping, maintenance, invoicing, notifications |
| 3. Booking | reservations, website, payments |
| 2. Domain | availability, pricing, taxation, services, guests, rooms |
| 1. Foundation | core, audit, accounts, hotels, localization |

Where a lower layer must react to a higher one (a payment succeeds, so a reservation is confirmed),
it publishes a domain event and the higher layer subscribes. `payments` knows about a **folio**
(a bill), not about reservations.

## 1.4 Preventing double bookings

This is the most important guarantee in the system.

**One table owns room time.** `availability_roomallocation` holds every claim on a physical room:
temporary holds, bookings and maintenance blocks. PostgreSQL rejects overlaps itself:

```sql
ALTER TABLE availability_roomallocation
  ADD CONSTRAINT no_overlapping_allocation
  EXCLUDE USING gist (room_id WITH =, stay WITH &&)
  WHERE (released_at IS NULL)
  DEFERRABLE INITIALLY IMMEDIATE;
```

`stay` is a half-open `daterange` `[check_in, check_out)`, so a departure and an arrival on the same
day do not collide. No application bug can get two active claims on one room past this constraint.

**Allocation algorithm**, inside one transaction:

1. Lock the requested room category rows (`SELECT … FOR UPDATE`, ordered by id to avoid deadlock).
2. Release every expired allocation in those categories (holds and unpaid bookings). The constraint cannot test `now()`, so this step is required.
3. Pick a free room, preferring the one that leaves the fewest one-night gaps.
4. If no single room is free but every night still has spare capacity, **repack**: defer the
   constraint and move unpinned future allocations between rooms of the same category.
5. Insert allocations and commit.

Guests book a **category**. The room number is provisional until check-in, or until staff pin it.
Step 4 means early provisional assignment never makes a sellable stay look unavailable.
Checked-in and pinned allocations never move, and neither does a stay arriving today or earlier,
because the guest may already be in the room; staff reassign those by hand. Repacking is therefore
best effort around the stays that are fixed.

**Holds** expire after a configurable time (default 15 minutes). Offline methods get their own
deadline (for example, a Multibanco reference or a bank transfer measured in days). When a hold
becomes a reservation that is still awaiting payment, its allocation turns into a `booking` that
keeps an expiry equal to the payment deadline; confirmation clears it. Celery beat releases expired
allocations every minute, cancelling unpaid reservations, and step 2 covers any delay.

**Late payment.** If money arrives after the hold was released, the system tries to allocate again.
If it cannot, the booking is flagged for staff to rebook or refund. It is never silently confirmed.

## 1.5 Reservation lifecycle

```mermaid
stateDiagram-v2
  [*] --> Pending
  Pending --> AwaitingPayment
  Pending --> Confirmed
  AwaitingPayment --> Confirmed
  Pending --> Cancelled
  AwaitingPayment --> Cancelled
  Confirmed --> Cancelled
  Cancelled --> Confirmed: late payment, room still free
  Confirmed --> NoShow
  Confirmed --> CheckedIn
  CheckedIn --> CheckedOut
```

The only way out of Cancelled is a late payment on a booking that expired unpaid.

A reservation has one or more room lines (group bookings). Each line has its own status, because
group members arrive and leave separately. The header status is derived from the lines.
Transitions go through one service function that checks permission, records history and emits events.

**Room operational status is separate.** A room has a housekeeping status (Dirty, Cleaning, Clean,
Inspected) and a service state (In service, Out of service). The six statuses in the brief are
computed for display, first match wins:

`Out of Service → Maintenance → Occupied → Cleaning → Reserved → Available`

Cancelling a reservation releases only its own allocation, so a maintenance block stays in place.

## 1.6 Security design

| Area | Design |
|---|---|
| Passwords | Argon2id, minimum length 12 for staff, common-password list |
| Tokens | Access token 10 minutes; rotating refresh token with reuse detection; both `httpOnly`, `Secure`, `SameSite=Lax`; CSRF token on unsafe methods |
| Sessions | Each sign-in is a revocable session with a single-use refresh token, listed in the user's profile |
| 2FA | TOTP, mandatory for anyone who can manage accounts, roles, hotel or finance settings, payment providers or refunds (by default: administrator, owner, manager, accountant) |
| Guests | No account needed. "Manage booking" sends a signed, expiring link to the booking email |
| Rate limits | Redis-backed, per IP and per account, strict on login, quote, hold and booking-link requests |
| Sensitive data | ID document numbers and provider secrets encrypted at application level (AES-GCM, rotatable keys), with an HMAC blind index for exact search |
| Documents | Private bucket, short-lived signed URLs, every access audited |
| Audit | Append-only table; a trigger blocks `UPDATE` and `DELETE` |
| Card data | Hosted fields or redirect only. Card numbers never reach our servers |
| Backups | Nightly encrypted dump with a restore drill ([operations](11-operations.md)). Continuous WAL archiving and automatic off-site copies are not set up |

## 1.7 Cross-cutting rules

- **Money:** `NUMERIC(14,2)` plus a 3-letter currency. Rounding is half-up per line. JSON carries amounts as strings.
- **Time:** timestamps in UTC. Stay dates are plain dates in the hotel's timezone.
- **Future multi-hotel:** every business table carries `hotel_id` and every query is scoped by it. Version 1 creates one hotel and has no hotel switcher.
- **Side effects:** events are written to an outbox table in the same transaction as the change, then delivered by Celery. A rolled-back booking never sends an email.
- **Analytics:** reads the transactional tables directly. No fact table or separate warehouse in version 1.
