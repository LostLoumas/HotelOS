# 5. Roles and permission matrix

Roles are seeded sets of permission codes. The backend checks **codes**, never role names, so a
hotel can adjust a role without a code change.

**SA** System Administrator · **OW** Owner · **MG** Manager · **RC** Receptionist · **AC** Accountant ·
**HK** Housekeeping · **MT** Maintenance. `●` granted, `–` not granted.

| Permission | SA | OW | MG | RC | AC | HK | MT |
|---|---|---|---|---|---|---|---|
| `accounts.manage` | ● | ● | ● | – | – | – | – |
| `roles.manage` | ● | ● | – | – | – | – | – |
| `audit.view` | ● | ● | ● | – | ● | – | – |
| `hotel.setup` | ● | ● | – | – | – | – | – |
| `hotel.view` | ● | ● | ● | ● | ● | ● | ● |
| `hotel.configure` | ● | ● | ● | – | – | – | – |
| `rooms.view` | ● | ● | ● | ● | ● | ● | ● |
| `rooms.manage` | ● | ● | ● | – | – | – | – |
| `rates.view` | ● | ● | ● | ● | ● | – | – |
| `rates.manage` | – | ● | ● | – | – | – | – |
| `services.view` | ● | ● | ● | ● | ● | – | – |
| `services.manage` | – | ● | ● | – | – | – | – |
| `reservations.view` | – | ● | ● | ● | ● | – | – |
| `reservations.create` | – | ● | ● | ● | – | – | – |
| `reservations.modify` | – | ● | ● | ● | – | – | – |
| `reservations.cancel` | – | ● | ● | ● | – | – | – |
| `reservations.override` | – | ● | ● | – | – | – | – |
| `frontdesk.operate` | – | ● | ● | ● | – | – | – |
| `guests.view` | – | ● | ● | ● | ● | – | – |
| `guests.manage` | – | ● | ● | ● | – | – | – |
| `guests.documents` | – | ● | ● | ● | – | – | – |
| `privacy.manage` | – | ● | ● | – | – | – | – |
| `charges.post` | – | ● | ● | ● | ● | – | – |
| `charges.reverse` | – | ● | ● | – | ● | – | – |
| `payments.view` | – | ● | ● | ● | ● | – | – |
| `payments.take` | – | ● | ● | ● | ● | – | – |
| `payments.confirm_offline` | – | ● | ● | – | ● | – | – |
| `payments.refund` | – | ● | ● | – | ● | – | – |
| `payments.refund_approve` | – | ● | ● | – | – | – | – |
| `payments.reconcile` | – | ● | – | – | ● | – | – |
| `payments.configure` | ● | ● | – | – | – | – | – |
| `finance.view` | – | ● | ● | – | ● | – | – |
| `finance.configure` | – | ● | – | – | ● | – | – |
| `tax.view` | ● | ● | ● | ● | ● | – | – |
| `tax.configure` | – | ● | – | – | ● | – | – |
| `tax.verify` | – | ● | – | – | ● | – | – |
| `invoices.view` | – | ● | ● | ● | ● | – | – |
| `invoices.issue` | – | ● | ● | ● | ● | – | – |
| `invoices.correct` | – | ● | – | – | ● | – | – |
| `invoices.export` | – | ● | – | – | ● | – | – |
| `invoices.configure` | ● | ● | – | – | ● | – | – |
| `housekeeping.view` | – | ● | ● | ● | – | ● | – |
| `housekeeping.work` | – | ● | ● | – | – | ● | – |
| `housekeeping.manage` | – | ● | ● | – | – | – | – |
| `housekeeping.inspect` | – | ● | ● | – | – | – | – |
| `maintenance.report` | ● | ● | ● | ● | – | ● | ● |
| `maintenance.work` | – | ● | ● | – | – | – | ● |
| `maintenance.block` | – | ● | ● | – | – | – | ● |
| `analytics.operations` | – | ● | ● | ● | ● | – | – |
| `analytics.financial` | – | ● | ● | – | ● | – | – |
| `reports.export` | – | ● | ● | – | ● | – | – |

## Guest

Guests have no staff permissions. Access is by object ownership: their own booking (through a signed
link or an optional account), their own payments and profile, and public content.

## Rules beyond the matrix

- **System Administrator** configures the platform and has no access to guest or financial records. An administrator who also runs the desk is given a combined role by the owner.
- **Refunds:** above a configurable amount, the approver must be a different user from the requester.
- **Escalation:** no one can grant a permission they do not hold, or change their own role. The last owner cannot be removed.
- **Housekeeping and maintenance** see room numbers, occupancy state and task notes, not guest names, prices or documents.
- **Always audited:** sign-in failures, role changes, configuration and tax changes, price overrides, penalty waivers, payments, refunds, fiscal documents, document reveals, privacy actions and exports.

Each user has one role per hotel. The "second role" case above is handled with a custom role that
combines both sets.
