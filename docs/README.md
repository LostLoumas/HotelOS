# HotelOS design pack

Status: approved. **Phases 1 to 7 are built**; nothing is deployed. Phase 4 has not met its exit
test: no payment has run against a real Stripe sandbox, and no certified invoicing provider is
connected (see [09-roadmap.md](09-roadmap.md)).

| # | Deliverable |
|---|---|
| 1 | [System architecture](01-architecture.md) |
| 2 | [Entity relationship diagrams](02-erd.md) |
| 3 | [Database schema](03-database-schema.md) |
| 4 | [API endpoint specification](04-api-spec.md) |
| 5 | [Roles and permission matrix](05-permissions.md) |
| 6 | [Country configuration model](06-country-configuration.md) |
| 7 | [Payment integration architecture](07-payments.md) |
| 8 | [Fiscal integration architecture](08-fiscal.md) |
| 9 | [Development roadmap](09-roadmap.md) |
| 10 | [Testing strategy](10-testing.md) |
| 11 | [Running in production](11-operations.md) |
| 12 | Staff guide: [English](12-staff-guide.md), [Português](12-staff-guide.pt.md) |

## Decisions to review

These are choices made while designing. Change any of them now, while it is cheap.

1. Guests book a room **category**; the physical room is provisional until check-in or pinned by staff.
2. A database exclusion constraint is the final guard against double booking.
3. HotelOS never issues fiscal documents itself; a certified provider does.
4. The System Administrator cannot see guest or financial records.
5. Two-factor authentication is mandatory for privileged roles (not in the brief).
6. "Partially Paid" is a bill status, not a transaction status.
7. The tax engine is built in Phase 2, not Phase 4.
