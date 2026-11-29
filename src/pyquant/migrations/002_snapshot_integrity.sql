-- Keep the exact quote decisions even when a failed draft is later edited.
CREATE TABLE build_input (
    build_attempt_id uuid NOT NULL REFERENCES build,
    quote_key text NOT NULL,
    quote_version_id uuid NOT NULL,
    decision_id uuid NOT NULL,
    PRIMARY KEY (build_attempt_id, quote_key),
    FOREIGN KEY (quote_key, quote_version_id) REFERENCES quote_version(quote_key, quote_version_id),
    FOREIGN KEY (quote_version_id, decision_id) REFERENCES quote_decision(quote_version_id, decision_id)
);

CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is immutable after publication', TG_TABLE_NAME USING ERRCODE='23514';
END;
$$;
CREATE TRIGGER frozen_ref BEFORE UPDATE OR DELETE ON reference_set
    FOR EACH ROW WHEN (OLD.state='PUBLISHED') EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_setting BEFORE UPDATE OR DELETE ON setting
    FOR EACH ROW WHEN (OLD.state='PUBLISHED') EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_trade BEFORE UPDATE OR DELETE ON trade_version
    FOR EACH ROW WHEN (OLD.version_state IN ('COMMITTED','SUPERSEDED','DISCARDED')) EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_context BEFORE UPDATE OR DELETE ON context FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_artifact BEFORE UPDATE OR DELETE ON artifact FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_quote BEFORE UPDATE OR DELETE ON quote_version FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_decision BEFORE UPDATE OR DELETE ON quote_decision FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE FUNCTION protect_locked_market() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND OLD.stopped_at IS NULL AND NEW.stopped_at IS NOT NULL
       AND length(trim(NEW.stop_reason))>0
       AND (to_jsonb(OLD) - ARRAY['stopped_at','stop_reason','successor_market_id'])
         = (to_jsonb(NEW) - ARRAY['stopped_at','stop_reason','successor_market_id'])
    THEN RETURN NEW;
    END IF;
    RAISE EXCEPTION 'locked market is immutable' USING ERRCODE='23514';
END;
$$;
CREATE TRIGGER locked_market BEFORE UPDATE OR DELETE ON market
    FOR EACH ROW WHEN (OLD.state='LOCKED') EXECUTE FUNCTION protect_locked_market();

CREATE FUNCTION market_child_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    identifiers uuid[];
    old_row jsonb := to_jsonb(OLD);
    new_row jsonb := to_jsonb(NEW);
BEGIN
    IF TG_TABLE_NAME='qa_check' THEN
        SELECT array_agg(market_id) INTO identifiers FROM qa_run
        WHERE qa_id IN ((old_row->>'qa_id')::uuid, (new_row->>'qa_id')::uuid);
    ELSE
        identifiers := ARRAY[(old_row->>'market_id')::uuid,(new_row->>'market_id')::uuid];
    END IF;
    PERFORM market_id FROM market WHERE market_id=ANY(identifiers) ORDER BY market_id FOR UPDATE;
    IF EXISTS (SELECT FROM market WHERE market_id=ANY(identifiers) AND state='LOCKED') THEN
        RAISE EXCEPTION 'locked market input, build or QA is immutable' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER market_quote_guard BEFORE INSERT OR UPDATE OR DELETE ON market_quote FOR EACH ROW EXECUTE FUNCTION market_child_guard();
CREATE TRIGGER market_component_guard BEFORE INSERT OR UPDATE OR DELETE ON market_component FOR EACH ROW EXECUTE FUNCTION market_child_guard();
CREATE TRIGGER market_qa_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_run FOR EACH ROW EXECUTE FUNCTION market_child_guard();
CREATE TRIGGER market_check_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_check FOR EACH ROW EXECUTE FUNCTION market_child_guard();
CREATE INDEX eligible_market ON market(scope,market_date DESC,locked_at DESC) WHERE state='LOCKED' AND stopped_at IS NULL;
CREATE INDEX trade_cutoff ON trade_version(trade_id,committed_at DESC);
