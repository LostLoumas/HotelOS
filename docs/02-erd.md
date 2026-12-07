# 2. Entity relationship diagrams

Split by domain for readability. Column detail is in [03-database-schema.md](03-database-schema.md).

## 2.1 Identity, hotel and rooms

```mermaid
erDiagram
  USER ||--o{ MEMBERSHIP : has
  HOTEL ||--o{ MEMBERSHIP : employs
  ROLE ||--o{ MEMBERSHIP : grants
  ROLE ||--o{ ROLE_PERMISSION : includes
  PERMISSION ||--o{ ROLE_PERMISSION : "listed in"
  USER ||--o{ USER_SESSION : opens
  HOTEL ||--|| HOTEL_SETTINGS : configured_by
  HOTEL ||--o{ ROOM_CATEGORY : offers
  HOTEL ||--o{ AMENITY : lists
  ROOM_CATEGORY ||--o{ ROOM : contains
  ROOM_CATEGORY ||--o{ BED_CONFIG : has
  ROOM_CATEGORY ||--o{ CATEGORY_PHOTO : shows
  ROOM_CATEGORY }o--o{ AMENITY : provides
  ROOM ||--o{ ROOM_ALLOCATION : "claimed by"
```

## 2.2 Reservations, availability and guests

```mermaid
erDiagram
  GUEST ||--o{ RESERVATION : books
  GUEST ||--o{ GUEST_DOCUMENT : holds
  GUEST ||--o{ DATA_REQUEST : raises
  RESERVATION ||--|{ RESERVATION_ROOM : contains
  RESERVATION ||--o{ STATUS_HISTORY : tracks
  RESERVATION ||--o{ RESERVATION_NOTE : annotated_by
  RESERVATION ||--|{ FOLIO : billed_on
  ROOM_CATEGORY ||--o{ RESERVATION_ROOM : "sold as"
  RESERVATION_ROOM ||--o{ ROOM_ALLOCATION : occupies
  RESERVATION_ROOM }o--o{ GUEST : "occupied by"
  RESERVATION_ROOM ||--o{ PRICE_SNAPSHOT : priced_by
  RESERVATION_ROOM ||--o{ STAY_NIGHT : yields
  QUOTE ||--o| RESERVATION : converts_to
  HOLD ||--|{ ROOM_ALLOCATION : reserves
  HOLD ||--o| RESERVATION : becomes
  MAINTENANCE_REQUEST ||--o{ ROOM_ALLOCATION : blocks
```

## 2.3 Pricing and taxation

```mermaid
erDiagram
  RATE_PLAN ||--o{ RATE_RULE : has
  ROOM_CATEGORY ||--o{ RATE_RULE : priced_by
  RATE_PLAN }o--|| CANCELLATION_POLICY : applies
  RATE_PLAN }o--o| DEPOSIT_POLICY : requires
  RATE_PLAN ||--o{ OCCUPANCY_FEE : charges
  PROMOTION }o--o{ RATE_PLAN : discounts
  TAX_JURISDICTION ||--o{ TAX_RATE : defines
  TAX_CATEGORY ||--o{ TAX_RATE : classifies
  TAX_JURISDICTION ||--o{ TOURIST_TAX_RULE : levies
  SERVICE }o--|| TAX_CATEGORY : taxed_as
```

## 2.4 Payments and invoicing

```mermaid
erDiagram
  FOLIO ||--o{ FOLIO_CHARGE : accrues
  FOLIO ||--o{ PAYMENT : settled_by
  PAYMENT ||--o{ REFUND : reversed_by
  PROVIDER_ACCOUNT ||--o{ PAYMENT : processes
  PROVIDER_ACCOUNT ||--o{ WEBHOOK_EVENT : receives
  RECONCILIATION_BATCH ||--o{ RECONCILIATION_LINE : contains
  PAYMENT ||--o| RECONCILIATION_LINE : matched_to
  FOLIO ||--o{ FISCAL_DOCUMENT : documented_by
  FISCAL_DOCUMENT ||--|{ FISCAL_DOCUMENT_LINE : lists
  FOLIO_CHARGE ||--o{ FISCAL_DOCUMENT_LINE : invoiced_as
  FISCAL_DOCUMENT ||--o{ FISCAL_DOCUMENT : credited_by
  FISCAL_DOCUMENT ||--o{ FISCAL_SUBMISSION : transmitted_in
```

## 2.5 Operations and platform

```mermaid
erDiagram
  ROOM ||--o{ HOUSEKEEPING_TASK : needs
  USER ||--o{ HOUSEKEEPING_TASK : assigned
  HOUSEKEEPING_TASK ||--o{ TASK_EVENT : logs
  ROOM ||--o{ MAINTENANCE_REQUEST : reports
  MAINTENANCE_REQUEST ||--o{ MAINTENANCE_COMMENT : discussed_in
  USER ||--o{ MAINTENANCE_REQUEST : handles
  SERVICE ||--o{ FOLIO_CHARGE : sold_as
  OUTBOX_EVENT ||--o{ NOTIFICATION : produces
  USER ||--o{ AUDIT_LOG : performs
```
