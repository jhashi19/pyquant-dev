-- Published terms stay immutable. Superseding only changes the version label.
DROP TRIGGER frozen_trade ON trade_version;
CREATE TRIGGER frozen_trade_update BEFORE UPDATE ON trade_version
FOR EACH ROW WHEN (
    OLD.version_state IN ('COMMITTED','SUPERSEDED','DISCARDED') AND NOT (
        OLD.version_state='COMMITTED' AND NEW.version_state='SUPERSEDED'
        AND (to_jsonb(OLD)-'version_state')=(to_jsonb(NEW)-'version_state')
    )
) EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_trade_delete BEFORE DELETE ON trade_version
FOR EACH ROW WHEN (OLD.version_state IN ('COMMITTED','SUPERSEDED','DISCARDED'))
EXECUTE FUNCTION reject_change();

-- A successful evaluation must point to the only attempt it published.
ALTER TABLE run ADD CONSTRAINT evaluation_publication_check CHECK (
    (status IN ('COMPLETED','COMPLETED_WITH_ERRORS')) = (published_attempt_id IS NOT NULL)
);

CREATE FUNCTION trade_terms_at(business_at timestamptz, record_cutoff timestamptz, target_trade uuid DEFAULT NULL)
RETURNS SETOF trade_version LANGUAGE sql STABLE
BEGIN ATOMIC
    WITH known AS (
        SELECT DISTINCT ON (trade_id) trade_version_id
        FROM trade_version
        WHERE committed_at <= record_cutoff AND (target_trade IS NULL OR trade_id=target_trade)
        ORDER BY trade_id, committed_at DESC, version_no DESC
    )
    SELECT v.* FROM known k
    JOIN trade_effective_slice s ON s.record_version_id=k.trade_version_id
    JOIN trade_version v ON v.trade_version_id=s.terms_version_id
    WHERE s.valid_range @> business_at;
END;

-- Use one decimal presentation for new imports and for quotes already adopted.
CREATE VIEW normalized_quote AS
SELECT quote_version_id, import_id, row_no, quote_key, raw_value, raw_unit,
       trim_scale(normalized_value) AS normalized_value, observed_at, source
FROM quote_version;
