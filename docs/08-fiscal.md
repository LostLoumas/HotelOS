# 8. Fiscal integration architecture

## 8.1 Principle

**HotelOS is not invoicing software.** An external certified provider issues every legal document:
its number, series, codes, signature and PDF. HotelOS sends the data, stores what comes back and
links it to the folio. Anything HotelOS prints itself is titled as a pro-forma statement or payment
receipt and says it is not a fiscal invoice.

## 8.2 Adapter

```python
class FiscalProvider(Protocol):
    def capabilities(self) -> FiscalCapabilities: ...  # country, document types, SAF-T, e-invoicing
    def validate(self, draft: FiscalDraft) -> list[Problem]: ...
    def issue(self, draft: FiscalDraft, key: str) -> IssuedDocument: ...
    def credit_note(self, original: str, draft: FiscalDraft, key: str) -> IssuedDocument: ...
    def get(self, provider_number: str) -> IssuedDocument: ...
    def find_by_key(self, key: str) -> IssuedDocument | None: ...
    def export_saft(self, period: DateRange) -> bytes: ...
```

Adapters: `fake` (development only, documents marked as invalid) and `manual` (staff issue the invoice
in the certified tool and record its number) are built. One real provider per country is still to be
chosen and built; until then SAF-T export answers `saft_not_supported`.

With `manual`, a document stays in Draft until its number is recorded, or it is discarded.

## 8.3 Issue flow

```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Submitting
  Submitting --> Issued
  Submitting --> Failed: rejected
  Submitting --> Unknown: timeout
  Unknown --> Issued: found by key
  Unknown --> Failed: confirmed absent
  Failed --> Submitting: retry
  Issued --> Credited: credit note
```

A timeout never triggers a blind re-send, because that can create a duplicate legal invoice. The
worker first looks the document up by key; if the provider cannot do that, a person checks.
Issued documents are immutable. Corrections are credit notes plus a new document.

Check-out does not depend on the provider being up: the departure completes, the document is queued,
and the dashboard shows it as outstanding. Whether this is acceptable under the legal timing rules
must be confirmed per country.

## 8.4 Portugal

| Requirement | Who covers it |
|---|---|
| AT-certified software, sequential series, ATCUD, QR code | Provider; we store the values |
| NIF on the document, tax breakdown, exemption reasons | We supply the data |
| SAF-T (PT) billing export | Provider |
| Qualified electronic signature on PDF invoices | Provider. Public sources date it to 1 January 2027, with a further delay proposed in the 2027 budget; check the approved law |

Candidate providers with APIs: InvoiceXpress, Moloni, Cegid Vendus.

## 8.5 Angola

| Requirement | Who covers it |
|---|---|
| AGT-certified software | Provider |
| Electronic invoicing and transmission to AGT | Provider |
| NIF, tax breakdown, references, credit notes | We supply and store |

**Time-critical.** Public sources say electronic invoicing became mandatory on 1 January 2026 for
large taxpayers and State suppliers, and extends in **2027** to the other VAT general and simplified
regime taxpayers (Decreto Presidencial n.º 71/25). An Angolan hotel should expect to need it from
its first day on HotelOS. Confirm the dates and the hotel's regime with its accountant.

Candidates must appear on AGT's list of certified systems and offer an API; Cegid Vendus and
Primavera are starting points to evaluate.

## 8.6 Audit and reporting

Every request, response, retry and correction is kept in `fiscal_submission` and `audit_log`. Reports:
tax breakdown by rate and period, tourist tax, documents by series, folios closed without a document,
and charges not yet invoiced, always per currency.

## 8.7 Not claimed

HotelOS makes no certification or compliance claim until a real provider is integrated, tested in its
test environment and signed off by the hotel's accountant.

## Sources consulted (December 2026, mostly vendor summaries, not official text)

- [Cegid Vendus: electronic invoicing in Angola](https://www.vendus.co.ao/blog/faturacao-eletronica-obrigatoria-angola/)
- [EY: Angola electronic invoicing from 1 January 2026](https://www.ey.com/pt_ao/technical/tax-alerts/facturacao-electronica-a-partir-de-1-de-janeiro-de-2026)
- [Sovos: Portugal postpones qualified signature](https://sovos.com/regulatory-updates/vat/portugal-postponement-of-qualified-electronic-signature-requirement-and-accounting-saf-t-approved/)
- [Lei n.º 14/23 (Angola VAT amendments)](https://lex.ao/docs/assembleia-nacional/2023/lei-n-o-14-23-de-28-de-dezembro/)
- [Multicaixa: online payment gateway](https://multicaixa.ao/pt/oferta/canais/comerciantes/gateway-de-pagamentos-online/)
- [SIBA frequently asked questions](https://siba.ssi.gov.pt/en/ajuda/perguntas-frequentes/)
