# 6. Country configuration model

## 6.1 Three layers

| Layer | Where it lives | Who changes it |
|---|---|---|
| **Country profile** (capabilities and defaults) | Versioned code in `localization/countries/pt.py`, `ao.py` | Developers |
| **Hotel configuration** (the chosen values) | `hotel`, `hotel_settings`, `provider_account`, `fiscal_provider_config` | Authorised staff |
| **Regulatory data** (rates, tourist tax) | Effective-dated database rows | Accountant, with sign-off |

```python
@dataclass(frozen=True)
class CountryProfile:
    code: str
    default_currency: str
    default_locale: str
    secondary_locales: tuple[str, ...]
    default_timezone: str
    tax_id_label: str
    tax_id_validator: Callable[[str], bool]
    tax_authority: str
    payment_methods: tuple[str, ...]
    fiscal_adapters: tuple[str, ...]
    guest_reporting: str | None
```

| | Portugal | Angola |
|---|---|---|
| Code | `PT` | `AO` |
| Currency | EUR | AOA |
| Locales | `pt-PT`, `en` | `pt-AO`, `en` |
| Timezone | `Europe/Lisbon` | `Africa/Luanda` |
| Tax ID | NIF (9 digits with check digit) | NIF (format check only, to be confirmed against AGT rules) |
| Authority | Autoridade Tributária e Aduaneira | Administração Geral Tributária |
| Methods | card, mb_way, multibanco, bank_transfer, cash | multicaixa_express, qr, bank_transfer, tpa, cash |
| Foreign-guest reporting | SIBA (AIMA) | To be confirmed with the migration service |

Profiles contain **no tax rates**.

## 6.2 Setup and later changes

1. The wizard asks for the country; the profile pre-fills currency, timezone, locale, tax profile and payment methods.
2. The hotel starts in `setup` status. Public booking opens only when the **go-live checklist** passes: a contact email, a published room with a public price, a verified accommodation tax rate, a payment method, and a privacy notice and booking terms. Invoicing must also be set up.
3. After go-live, currency, timezone and locales can be changed with `hotel.configure`, with a warning and an audit entry. Existing reservations, folios and documents keep their original currency. Rate plans are not converted; a new currency needs new rate plans.
4. Country cannot be changed after the first reservation, because fiscal history depends on it.

## 6.3 Localisation

- Interface strings: `messages/{locale}.json`. `pt-AO` overrides `pt-PT` only where wording differs. CI fails on a missing `pt-PT` or `en` key.
- Hotel content (room names, descriptions, policies): translated JSON fields edited in the dashboard.
- Formatting: `Intl` in the browser, Babel on the server (emails, exports). Currency comes from the record, never from the locale.
- URLs: `/{locale}/…`. The guest's choice is remembered and saved on the reservation, and every later email uses it.

## 6.4 Tax calculation

Input: jurisdiction, tax category, supply date, conditions. Output: exactly one rate row, or an
error. A missing rate blocks the sale; the system never assumes zero. The row id is stored in the
price snapshot, so later rate changes do not alter past bookings.

Which date decides the rate (booking, stay night or invoice) must be confirmed by the accountant.
The default is the stay night.

## 6.5 Tourist tax

A separate calculator reads `tourist_tax_rule` for the hotel's municipality: basis, amount, maximum
chargeable nights, minimum age, exemptions, season and validity. It produces its own folio line and
invoice line, and a monthly report. A hotel with no rule has no tourist tax, and the checklist asks
the owner to confirm that.

## 6.6 Seed data policy

Development seeds contain example rates marked **unverified**. Unverified rates cannot be used by a
live hotel.

Why this matters: public sources describe a reduced 7% Angolan VAT rate for hotel and restaurant
services, against a 14% general rate, with conditions attached to the reduced rate. Whether a given
hotel qualifies is a question for its accountant, not for code.

## 6.7 Obligations missing from the brief (to confirm with a local adviser)

| Item | Country | Proposed handling |
|---|---|---|
| Reporting foreign guests to SIBA (sources say within 3 working days of arrival) | PT | Fields captured at check-in; staff copy a spreadsheet export into SIBA. No upload file or transmission |
| Link to the electronic complaints book (*Livro de Reclamações*) on the website | PT | Footer link, setup field |
| Guest register and foreign-guest reporting | AO | Still unconfirmed. The same spreadsheet is available |
| Data protection law (Lei n.º 22/11), including transfers abroad | AO | Decide hosting region with legal advice |
