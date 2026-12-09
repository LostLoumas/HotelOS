"""Compare a statement (provider settlements or a bank export) with what we recorded."""

import csv
import io
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from apps.core.errors import DomainError

from .models import (
    RECEIVED,
    Payment,
    ProviderAccount,
    ReconciliationBatch,
    ReconciliationLine,
)

MAX_ROWS = 5000
Status = ReconciliationLine.Status


def parse(text: str) -> list[dict]:
    """Columns: reference, amount, fee (optional). Comma files, or semicolon with decimal comma."""
    text = text.lstrip("﻿").strip()
    delimiter = ";" if ";" in text.split("\n", 1)[0] else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    names = [name.strip().lower() for name in reader.fieldnames or []]
    if not {"reference", "amount"} <= set(names):
        raise DomainError("statement_invalid", "The file needs reference and amount columns.")
    reader.fieldnames = names

    def number(value: str) -> Decimal:
        value = (value or "0").strip().replace(" ", "")
        if delimiter == ";":
            value = value.replace(".", "").replace(",", ".")
        return Decimal(value)

    rows = []
    for index, row in enumerate(reader, start=2):
        try:
            amount, fee = number(row["amount"]), number(row.get("fee", ""))
            valid = amount.is_finite() and fee.is_finite() and amount > 0 and fee >= 0
            valid = valid and max(amount, fee) < Decimal("1e11")
        except InvalidOperation:
            valid = False
        if not valid or not (row["reference"] or "").strip():
            raise DomainError("statement_invalid", f"Check line {index} of the file.")
        rows.append({"reference": row["reference"].strip()[:255], "amount": amount, "fee": fee})
        if len(rows) > MAX_ROWS:
            raise DomainError("statement_invalid", f"At most {MAX_ROWS} lines per file.")
    if not rows:
        raise DomainError("statement_invalid", "The file has no lines.")
    return rows


def candidates(hotel_id, account, currency: str):
    """Received payments of this source and currency that no statement has settled yet."""
    queryset = Payment.objects.filter(
        hotel_id=hotel_id, currency=currency, status__in=RECEIVED, provider_account=account
    ).exclude(reconciliations__status=Status.MATCHED)
    return queryset if account else queryset.exclude(method="cash")


@transaction.atomic
def import_statement(hotel_id, *, account_id, currency, label, text, actor):
    account = None
    if account_id:
        account = ProviderAccount.objects.filter(pk=account_id, hotel_id=hotel_id).first()
        if not account:
            raise DomainError("not_found", "Unknown account.", status=404)
    rows = parse(text)
    batch = ReconciliationBatch.objects.create(
        hotel_id=hotel_id,
        provider_account=account,
        currency=currency,
        label=label,
        created_by=actor,
    )
    for row in rows:
        reference = row["reference"]
        found = list(
            candidates(hotel_id, account, currency)
            .filter(
                Q(provider_ref=reference)
                | Q(reference__iexact=reference)
                | Q(folio__reservation__reference__iexact=reference)
            )
            .distinct()
        )
        exact = [p for p in found if p.amount == row["amount"]]
        if exact:
            payment, status = exact[0], Status.MATCHED
        elif found:
            payment, status = found[0], Status.MISMATCH
        else:
            payment, status = None, Status.UNMATCHED
        ReconciliationLine.objects.create(
            hotel_id=hotel_id,
            batch=batch,
            payment=payment,
            external_ref=reference,
            amount=row["amount"],
            fee=row["fee"],
            status=status,
        )
    audit.record(
        "reconciliation.imported",
        actor=actor,
        hotel_id=hotel_id,
        obj=batch,
        changes={"lines": len(rows), "currency": currency},
    )
    return batch


@transaction.atomic
def match(hotel_id, batch_id, line_id, payment_id, actor) -> ReconciliationBatch:
    """A person pairs a line the reference could not."""
    line = (
        ReconciliationLine.objects.select_for_update(of=("self",))
        .select_related("batch")
        .filter(pk=line_id, batch_id=batch_id, hotel_id=hotel_id)
        .first()
    )
    if not line or line.status == Status.MATCHED:
        raise DomainError("not_found", "No open line to match.", status=404)
    batch = line.batch
    payment = (
        candidates(hotel_id, batch.provider_account, batch.currency).filter(pk=payment_id).first()
    )
    if not payment or payment.amount != line.amount:
        raise DomainError("match_invalid", "Amount, currency and source must agree.", status=409)
    line.payment, line.status = payment, Status.MATCHED
    line.save(update_fields=["payment", "status", "updated_at"])
    audit.record(
        "reconciliation.matched",
        actor=actor,
        hotel_id=hotel_id,
        obj=batch,
        changes={"payment": str(payment.id), "line": line.external_ref},
    )
    return batch
