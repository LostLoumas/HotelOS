# 3. Database schema

Design-level schema. Django migrations become the source of truth from Phase 1.

## 3.1 Conventions

- Primary keys are UUIDv7 (`id`). Public booking references are separate random codes.
- Every table has `created_at` and `updated_at`. Business tables have `hotel_id` (not repeated below).
- `money` = `NUMERIC(14,2)`; the row also has `currency CHAR(3) CHECK (currency IN ('EUR','AOA'))`.
- `i18n` = `JSONB` keyed by locale: `{"pt-PT": "…", "en": "…"}`. `pt-AO` falls back to `pt-PT`.
- `🔒` = encrypted at application level.
- Financial, fiscal and audit rows are never hard-deleted.

## 3.2 accounts, hotels, localization

| Table | Columns | Constraints |
|---|---|---|
| `user` | email, password_hash, full_name, preferred_locale, is_active, totp_secret🔒, last_login_at | unique lower(email) |
| `user_session` | user_id, refresh_hash, previous_hash, rotated_at, user_agent, ip, expires_at, revoked_at | only hashes of tokens are stored |
| `role` | code, name i18n, is_system | unique (hotel_id, code) |
| `permission` | code, description | unique code |
| `role_permission` | role_id, permission_id | unique pair |
| `membership` | user_id, role_id, is_active | unique (user_id, hotel_id) |
| `hotel` | name, legal_name, country_code, nif, address, municipality, phone, email, timezone, default_currency, default_locale, status (`setup`, `live`) | country_code IN (`PT`,`AO`) |
| `hotel_settings` | check_in_time, check_out_time, hold_minutes, prices_include_tax, enabled_locales, retention_days_documents, retention_years_guest, booking_cutoff, branding JSONB | one per hotel |
| `exchange_rate` | base, quote, rate NUMERIC(18,8), effective_at, source, entered_by | rate > 0; rows are immutable |

Website (one `site_content` per hotel): translated tagline, description, dining, location, privacy
notice and booking terms; map link; `pay_at_hotel`, `bank_transfer`, `bank_details`, `transfer_days`.
`gallery_photo` (image, alt, sort_order, is_hero) and `testimonial` (quote, author, source,
sort_order, is_published).

## 3.3 rooms and availability

| Table | Columns | Constraints |
|---|---|---|
| `room_category` | code, slug, name i18n, description i18n, max_adults, max_children, max_occupancy, base_occupancy, size_m2, sort_order, is_published | unique (hotel_id, code), (hotel_id, slug); base ≤ max |
| `bed_config` | category_id, bed_type, quantity, is_alternative | quantity > 0 |
| `amenity` | code, name i18n, icon | unique (hotel_id, code) |
| `category_amenity` | category_id, amenity_id | unique pair |
| `category_photo` | category_id, storage_key, alt i18n, sort_order | |
| `room` | category_id, number, floor, service_state, housekeeping_status, notes | unique (hotel_id, number) |
| `room_allocation` | room_id, stay `DATERANGE`, kind (`hold`,`booking`,`block`), hold_id, reservation_room_id, maintenance_request_id, expires_at, pinned, released_at | exclusion constraint (see 01 §1.4); non-empty bounded range; exactly one source set, matching `kind`; `expires_at` required for holds |
| `hold` | token_hash, quote_id, expires_at, status (`active`,`converted`,`released`,`expired`) | index (status, expires_at) |

A block without a maintenance request (owner use, renovation) is recorded as a maintenance request
of type `block`, so the "exactly one source" rule always holds.

## 3.4 pricing and services

| Table | Columns | Constraints |
|---|---|---|
| `cancellation_policy` | name i18n, tiers JSONB (`days_before`, `penalty_type`, `value`), no_show_penalty | validated schema |
| `deposit_policy` | type (`percent`,`nights`,`fixed`), value, due (`on_booking`,`days_before`), due_days | |
| `rate_plan` | code, name i18n, currency, cancellation_policy_id, deposit_policy_id, min_stay, max_stay, is_public, is_active | unique (hotel_id, code) |
| `rate_rule` | rate_plan_id, category_id, kind (`standard`,`seasonal`,`weekend`,`event`,`promo`), start_date, end_date (inclusive), weekdays[], nightly_price money, priority, closed_to_arrival | price ≥ 0 |
| `occupancy_fee` | rate_plan_id, guest_type (`adult`,`child`), age_from, age_to, amount money, basis | no overlapping age bands |
| `promotion` | code, discount_type, value, booking_window, stay_window, min_nights, usage_limit, used_count | unique (hotel_id, code) |
| `length_discount` | rate_plan_id, min_nights, percent | unique (rate_plan_id, min_nights) |
| `quote` | request JSONB, result JSONB, currency, total money, expires_at | immutable |
| `price_snapshot` | reservation_room_id, version, currency, data JSONB, total money, reason | unique (reservation_room_id, version); trigger blocks `UPDATE`/`DELETE` |
| `service` | code, kind, name i18n, price money, price_basis (`per_stay`,`per_night`,`per_person`,`per_person_night`,`per_unit`), tax_category_id, bookable_online, is_active | |

For each night the applicable rule with the highest `priority` wins; ties are rejected when the rule
is saved. A snapshot stores nightly lines, fees, discounts, services, tax lines with the rate ids
used, tourist tax, deposit terms and cancellation terms.

## 3.5 guests

| Table | Columns | Constraints |
|---|---|---|
| `guest` | full_name, email, phone, nationality, residence_country, birth_date, address JSONB, nif, preferred_locale, user_id, merged_into_id, anonymised_at | index lower(email), phone, name (trigram) |
| `guest_document` | guest_id, type, number🔒, number_index (HMAC), issuing_country, expires_on, scan_key, purge_after | |
| `consent` | guest_id, purpose, granted, source, recorded_at | append-only |
| `data_request` | guest_id, type (`access`,`correction`,`erasure`), status, due_at, resolved_by, outcome_note | |

`guest_document`, `consent` and `data_request` arrive in Phase 5.

Erasure **anonymises** the guest where invoices or legal registers must be kept. Reservation history
and special requests come from reservations. `birth_date` is collected only when a legal register or
a child or tourist-tax rule needs it.

## 3.6 reservations

| Table | Columns | Constraints |
|---|---|---|
| `reservation` | reference, booker_guest_id, status, source (`website`,`walk_in`,`phone`,`email`,`staff`,`other`), is_group, group_name, locale, currency, special_requests, payment_due_at, payment_method, terms_accepted_at, quote_id, created_by, cancelled_at, cancel_reason, version | unique reference; `version` for optimistic locking |
| `reservation_room` | reservation_id, category_id, rate_plan_id, check_in, check_out, adults, children_ages[], status, arrived_at, departed_at, currency | check_out > check_in; adults ≥ 1 |
| `reservation_room_guest` | reservation_room_id, guest_id, is_primary | one primary per room |
| `status_history` | reservation_id, reservation_room_id, from_status, to_status, actor_id, reason | append-only |
| `reservation_note` | reservation_id, author_id, body, pinned | internal only |
| `stay_night` (Phase 6) | reservation_room_id, date, category_id, net_room_revenue money, state | unique (reservation_room_id, date) |

## 3.7 taxation

| Table | Columns | Constraints |
|---|---|---|
| `tax_jurisdiction` | country_code, region, municipality | unique triple |
| `tax_category` | code (`accommodation`,`food`,`beverage`,`spa`,`transport`,`other`…), name i18n | |
| `tax_rate` | jurisdiction_id, category_id, tax_code, rate NUMERIC(7,4), exemption_reason, note, valid_from, valid_to (inclusive), verified_by, verified_at | no overlap for (jurisdiction, category); verified rows only allow ending the period |
| `tourist_tax_rule` | jurisdiction_id, basis (`person_night`,`room_night`,`percent`), amount, currency, max_nights, min_age, months[], vat_category_id, note, valid_from, valid_to, verified_by, verified_at | no overlap per jurisdiction |

## 3.8 payments

| Table | Columns | Constraints |
|---|---|---|
| `folio` | reservation_id, currency, status (`open`,`closed`); payment status is computed | unique (reservation_id, currency); unique (id, currency) |
| `folio_charge` | folio_id, currency, type (`room`,`service`,`tourist_tax`,`penalty`,`adjustment`), source_id, description, service_date, quantity, unit_price, net, tax, gross, tax_rate_id, reverses_id, posted_by | FK (folio_id, currency) → folio; immutable, corrected by reversal |
| `provider_account` | provider, method_types[], mode (`sandbox`,`live`), credentials🔒, is_active | unique (hotel_id, provider) |
| `payment` | folio_id, currency, amount, method, provider_account_id, purpose (`deposit`,`balance`,`full`), status, provider_ref, reference, attention, idempotency_key, expires_at, paid_at, recorded_by, instructions JSONB | FK (folio_id, currency) → folio; amount > 0; unique idempotency_key; unique (provider_account_id, provider_ref) |
| `refund` | payment_id, currency, amount, status, reason, reference, provider_ref, requested_by, approved_by, idempotency_key, completed_at | sum of refunds ≤ payment (checked under row lock) |
| `webhook_event` | provider_account_id, external_id, kind, object_ref, event_type, processed_at (verified events only; bodies are not kept) | unique (provider_account_id, external_id) |
| `payment_settings` | refund_approval_above JSONB (per currency) | one per hotel |
| `reconciliation_batch` | provider_account_id (empty for a bank statement), currency, label, created_by | |
| `reconciliation_line` | batch_id, payment_id, external_ref, amount, fee, status (`matched`,`mismatch`,`unmatched`) | a payment is matched once |

## 3.9 invoicing

| Table | Columns | Constraints |
|---|---|---|
| `fiscal_provider_config` | adapter, credentials🔒, software_name | one per hotel |
| `fiscal_document` | folio_id, type, status, customer JSONB, currency, net, tax, gross, provider_number, series, atcud, qr_payload, certification_ref, adapter, reason, error, issued_at, corrects_id, idempotency_key, created_by | immutable once issued; unique (hotel_id, provider_number) |
| `fiscal_document_line` | document_id, folio_charge_id, description, quantity, unit_price, net, tax_code, tax_rate, tax, exemption_reason | |
| `fiscal_submission` | document_id, attempt, request_hash, response, status, error | append-only |

## 3.10 housekeeping, maintenance, notifications, platform

| Table | Columns |
|---|---|
| `housekeeping_task` | room_id, date, type (`departure`,`stayover`,`deep`,`inspection`), status, priority, assignee_id, notes |
| `task_event` | task_id, actor_id, from_status, to_status, note |
| `inspection` | task_id, inspector_id, passed, notes |
| `maintenance_request` | room_id, type (`repair`,`block`), title, description, priority (`low`,`normal`,`high`,`urgent`), status, reported_by, assignee_id, blocks_room, resolved_at |
| `maintenance_comment` | request_id, author_id, body, attachment_key |
| `outbox_event` | topic, payload, processed_at, attempts |
| `notification` | event_id, channel, recipient, template, locale, status, dedupe_key (unique), sent_at, error |
| `idempotency_record` | key, scope, request_hash, response, expires_at |
| `audit_log` | actor_id, action, object_type, object_id, changes (redacted), ip, request_id, at — append-only |
