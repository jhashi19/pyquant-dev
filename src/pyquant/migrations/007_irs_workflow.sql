-- Preserve incomplete contract input until preview/commit validates both legs.
ALTER TABLE irs_terms ADD COLUMN entered_terms jsonb;
ALTER TABLE market ADD COLUMN refresh_required_components text[] NOT NULL DEFAULT '{}';
CREATE TABLE market_fixing_revision (
    market_id uuid NOT NULL REFERENCES market,
    revision integer NOT NULL,
    old_set_id uuid NOT NULL REFERENCES fixing_set,
    new_set_id uuid NOT NULL REFERENCES fixing_set,
    reason text NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (market_id,revision)
);
CREATE TRIGGER frozen_market_fixing_revision BEFORE UPDATE OR DELETE ON market_fixing_revision
    FOR EACH ROW EXECUTE FUNCTION reject_change();
