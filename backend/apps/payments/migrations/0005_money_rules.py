from django.db import migrations

FORWARD = """
ALTER TABLE payments_payment ADD CONSTRAINT payment_in_folio_currency
  FOREIGN KEY (folio_id, currency) REFERENCES payments_folio (id, currency);
ALTER TABLE payments_refund ADD CONSTRAINT refund_in_payment_currency
  FOREIGN KEY (payment_id, currency) REFERENCES payments_payment (id, currency);
CREATE FUNCTION money_record_kept() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'payments and refunds are never deleted';
END $$;
CREATE TRIGGER payment_no_delete BEFORE DELETE ON payments_payment
  FOR EACH ROW EXECUTE FUNCTION money_record_kept();
CREATE TRIGGER refund_no_delete BEFORE DELETE ON payments_refund
  FOR EACH ROW EXECUTE FUNCTION money_record_kept();
"""

REVERSE = """
DROP TRIGGER refund_no_delete ON payments_refund;
DROP TRIGGER payment_no_delete ON payments_payment;
DROP FUNCTION money_record_kept();
ALTER TABLE payments_refund DROP CONSTRAINT refund_in_payment_currency;
ALTER TABLE payments_payment DROP CONSTRAINT payment_in_folio_currency;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0004_foliocharge_description_provideraccount_payment_and_more")
    ]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
