-- The confirmation trigger moves the pointer while the successor is still a
-- draft. Its deferred check verifies CONFIRMED at the end of the transaction.
CREATE FUNCTION check_fixing_successor() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM fixing_version
        WHERE fixing_key_id=OLD.fixing_key_id AND fixing_version_id=NEW.current_version_id
          AND state='DRAFT' AND previous_version_id IS NOT DISTINCT FROM OLD.current_version_id
    ) THEN
        RAISE EXCEPTION 'current fixing must advance to its successor' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER fixing_successor BEFORE UPDATE OF current_version_id ON fixing_key
    FOR EACH ROW WHEN (OLD.current_version_id IS DISTINCT FROM NEW.current_version_id)
    EXECUTE FUNCTION check_fixing_successor();
CREATE TRIGGER keep_fixing_key BEFORE DELETE ON fixing_key FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER keep_fixing_set BEFORE DELETE ON fixing_set FOR EACH ROW EXECUTE FUNCTION reject_change();

-- Drafts can save partial terms. Both states visible to historical pricing
-- must have complete terms, payments and observation periods.
ALTER TABLE irs_terms
    ALTER receive_float DROP NOT NULL, ALTER fixed_rate DROP NOT NULL, ALTER spread DROP NOT NULL,
    ALTER index_id DROP NOT NULL, ALTER tenor DROP NOT NULL,
    ALTER fixed_schedule DROP NOT NULL, ALTER float_schedule DROP NOT NULL;

CREATE FUNCTION validate_irs_schedule(vid uuid, payment_ccy text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM irs_terms WHERE trade_version_id=vid
          AND num_nonnulls(receive_float,fixed_rate,spread,index_id,tenor,fixed_schedule,float_schedule)=7
          AND fixed_schedule<>'null'::jsonb AND float_schedule<>'null'::jsonb
    ) THEN
        RAISE EXCEPTION 'IRS % requires complete fixed and floating terms', vid USING ERRCODE='23514';
    END IF;

    IF (SELECT count(DISTINCT leg) FROM irs_period WHERE trade_version_id=vid)<>2 OR EXISTS (
        SELECT FROM (
            SELECT p.*, lag(end_date) OVER (PARTITION BY leg ORDER BY period_no) AS previous_end
            FROM irs_period p WHERE trade_version_id=vid
        ) p
        WHERE p.previous_end<>p.start_date
           OR NOT EXISTS (SELECT FROM payment e WHERE (e.trade_version_id,e.leg,e.period_no)=
               (vid,p.leg,p.period_no) AND e.payment_date=p.payment_date AND e.ccy=payment_ccy)
           OR (p.leg='FLOAT' AND NOT EXISTS (SELECT FROM irs_observation o WHERE
               (o.trade_version_id,o.period_no)=(vid,p.period_no)))
    ) THEN
        RAISE EXCEPTION 'IRS % requires ordered periods, payments and observations on both legs', vid USING ERRCODE='23514';
    END IF;

    -- Weekend stubs can start after the fixing date. The applied intervals
    -- must nevertheless partition the entire coupon, in observation order.
    IF EXISTS (
        SELECT FROM (
            SELECT o.applied_from,o.applied_to,o.observation_date,
                lag(o.observation_date) OVER w AS previous_fixing,
                lag(o.applied_to,1,p.start_date) OVER w AS expected_start,
                lead(o.applied_from,1,p.end_date) OVER w AS expected_end
            FROM irs_observation o JOIN irs_period p USING(trade_version_id,leg,period_no)
            WHERE o.trade_version_id=vid
            WINDOW w AS (PARTITION BY o.period_no ORDER BY o.observation_no)
        ) spans
        WHERE applied_from<>expected_start OR applied_to<>expected_end OR observation_date<=previous_fixing
    ) THEN
        RAISE EXCEPTION 'IRS % observations must cover each coupon once and in order', vid USING ERRCODE='23514';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION require_irs_schedule() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM validate_irs_schedule(NEW.trade_version_id,NEW.cf_ccy);
    RETURN NEW;
END;
$$;
DROP TRIGGER commit_irs ON trade_version;
CREATE TRIGGER commit_irs BEFORE INSERT OR UPDATE ON trade_version
    FOR EACH ROW WHEN (NEW.product='IRS' AND NEW.version_state IN ('COMMITTED','SUPERSEDED'))
    EXECUTE FUNCTION require_irs_schedule();

-- Stop the upgrade on inconsistent published history, preserving the old DB
-- for inspection rather than guessing contract terms or a fixing lineage.
SELECT validate_irs_schedule(trade_version_id,cf_ccy) FROM trade_version
    WHERE product='IRS' AND version_state IN ('COMMITTED','SUPERSEDED');
DO $$
DECLARE bad_key uuid;
BEGIN
    SELECT fixing_key_id INTO bad_key FROM (
        SELECT v.*, k.current_version_id,
            lag(fixing_version_id) OVER w AS predecessor,
            lead(fixing_version_id) OVER w AS successor,
            lag(confirmed_at) OVER w AS previous_confirmation
        FROM fixing_version v JOIN fixing_key k USING(fixing_key_id)
        WHERE v.confirmed_at IS NOT NULL
        WINDOW w AS (PARTITION BY fixing_key_id ORDER BY version_no)
    ) history
    WHERE previous_version_id IS DISTINCT FROM predecessor OR confirmed_at<previous_confirmation
       OR (successor IS NULL AND (state<>'CONFIRMED' OR current_version_id IS DISTINCT FROM fixing_version_id))
    LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'inconsistent history for fixing key %', bad_key USING ERRCODE='23514';
    END IF;
END;
$$;
