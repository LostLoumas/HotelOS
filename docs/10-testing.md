# 10. Testing strategy

## 10.1 Tools and layers

| Layer | Tools | Notes |
|---|---|---|
| Unit | pytest, Vitest | Pure logic: money, pricing, tax, state machines |
| Property-based | Hypothesis | Random stays, rates and allocations |
| Integration | pytest-django on **real PostgreSQL** | SQLite cannot test exclusion constraints or row locks |
| Concurrency | pytest with parallel real transactions | Run repeatedly in CI |
| API contract | OpenAPI schema check | Generated client must compile |
| End to end | Playwright | Booking, check-in, check-out; mobile and desktop |
| Accessibility | axe in Playwright | WCAG 2.2 AA target |
| Provider sandbox | pytest marker `sandbox` | Runs nightly when sandbox credentials exist; reported as **skipped**, not passed, when they do not |
| Static | ruff, mypy, ESLint, `tsc`, import-linter, dependency audit | On every push |

## 10.2 Required coverage

| Area from the brief | Key cases |
|---|---|
| Authentication | Login, refresh rotation and reuse, lockout, reset, 2FA, session revocation |
| Permissions | Every endpoint × every role, generated from the matrix; cross-hotel access denied; an endpoint with no declared permission fails the build |
| Reservation creation | All sources, group booking, idempotent retry |
| Double booking | 50 parallel requests for the last room give exactly 1 success; direct SQL insert of an overlap is rejected; repacking never moves a pinned or checked-in stay |
| Availability | Same-day turnover, maintenance blocks, cancellation leaves blocks intact |
| Holds | Expiry, release job, expired hold reused, late payment after expiry |
| Pricing | Rule priority, weekends, long stay, child bands, penalties, rounding; snapshot cannot be changed |
| Currency | No float anywhere; cross-currency write rejected; reports never sum EUR with AOA |
| Tax | Effective-date boundaries, missing rate blocks sale, tourist-tax cap and age exemptions |
| Webhooks | Bad signature, duplicate, out of order, amount mismatch |
| Refunds | Partial, over-refund, concurrent refunds, approval rule |
| Check-in and check-out | Room not ready, balance due, early and late, housekeeping task created |
| Invoice integration | Timeout does not duplicate, credit note, immutability |
| Language switching | Every key present; emails use the booking's locale; formatting per locale |
| Country configuration | PT and AO setup defaults; currency change keeps old bookings |

## 10.3 Quality gates

- CI must pass before merge.
- Branch coverage at least 90% for availability, pricing, taxation and payments; 80% elsewhere.
- Every production bug gets a failing test first.
- Test data is synthetic. Real guest data is never copied into development.
- Before go-live: load test of search and booking, restore drill, security review.
