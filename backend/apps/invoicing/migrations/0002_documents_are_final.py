from django.db import migrations

FORWARD = """
CREATE FUNCTION fiscal_document_rules() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'fiscal documents are never deleted';
  END IF;
  IF OLD.status IN ('issued', 'credited') THEN
    IF (to_jsonb(NEW) - 'status' - 'updated_at') <> (to_jsonb(OLD) - 'status' - 'updated_at')
       OR NOT (NEW.status = OLD.status OR (OLD.status = 'issued' AND NEW.status = 'credited'))
    THEN
      RAISE EXCEPTION 'issued fiscal documents are immutable';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER fiscal_document_final BEFORE UPDATE OR DELETE ON invoicing_fiscaldocument
  FOR EACH ROW EXECUTE FUNCTION fiscal_document_rules();
CREATE FUNCTION fiscal_record_kept() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'fiscal lines and submissions are append-only';
END $$;
CREATE TRIGGER fiscal_line_final BEFORE UPDATE OR DELETE ON invoicing_fiscaldocumentline
  FOR EACH ROW EXECUTE FUNCTION fiscal_record_kept();
CREATE TRIGGER fiscal_submission_final BEFORE UPDATE OR DELETE ON invoicing_fiscalsubmission
  FOR EACH ROW EXECUTE FUNCTION fiscal_record_kept();
"""

REVERSE = """
DROP TRIGGER fiscal_submission_final ON invoicing_fiscalsubmission;
DROP TRIGGER fiscal_line_final ON invoicing_fiscaldocumentline;
DROP TRIGGER fiscal_document_final ON invoicing_fiscaldocument;
DROP FUNCTION fiscal_record_kept();
DROP FUNCTION fiscal_document_rules();
"""


class Migration(migrations.Migration):
    dependencies = [("invoicing", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
