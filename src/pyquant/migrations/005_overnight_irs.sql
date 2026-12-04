ALTER TABLE trade_version DROP CONSTRAINT trade_version_product_check,
    ADD CHECK (product IN ('DISCOUNT_BOND','IRS')),
    ADD UNIQUE (trade_version_id,product),
    DROP CONSTRAINT trade_version_check,
    ADD CHECK (
        (version_state IN ('DRAFT','DISCARDED') AND committed_at IS NULL)
        OR (version_state IN ('COMMITTED','SUPERSEDED') AND committed_at IS NOT NULL
            AND num_nonnulls(ref_id,effective_from,notional,trade_date,book_key,cf_ccy,collateral_ccy)=7
            AND notional>0 AND (
                product='IRS' OR
                (num_nonnulls(redemption_amount,purchase_amount,settlement_date,maturity_date,side,issuer_key,payment_rule)=7
                 AND redemption_amount>0 AND purchase_amount>0 AND trade_date<=settlement_date
                 AND settlement_date<=maturity_date)
            ))
    );

-- Each IRS has one fixed and one floating leg. The common receive_float flag
-- makes their directions opposite, including for an amended contract version.
CREATE TABLE irs_terms (
    trade_version_id uuid PRIMARY KEY, product text GENERATED ALWAYS AS ('IRS'::text) STORED,
    receive_float boolean NOT NULL, fixed_rate amount_value NOT NULL, spread amount_value NOT NULL,
    index_id text NOT NULL, tenor text NOT NULL CHECK (tenor='ON'),
    fixed_schedule jsonb NOT NULL, float_schedule jsonb NOT NULL,
    UNIQUE (trade_version_id,index_id),
    FOREIGN KEY (trade_version_id,product) REFERENCES trade_version(trade_version_id,product)
);
CREATE TABLE irs_period (
    trade_version_id uuid NOT NULL REFERENCES irs_terms,
    leg text NOT NULL CHECK (leg IN ('FIXED','FLOAT')), period_no int NOT NULL CHECK (period_no>0),
    start_date date NOT NULL, end_date date NOT NULL, payment_date date NOT NULL,
    PRIMARY KEY (trade_version_id,leg,period_no), CHECK (start_date<end_date AND end_date<=payment_date)
);
ALTER TABLE payment ALTER COLUMN amount DROP NOT NULL,
    ADD leg text, ADD period_no int,
    ADD CHECK ((leg IS NULL)=(period_no IS NULL)),
    ADD CHECK ((amount IS NULL)=(leg IS NOT NULL AND leg='FLOAT')),
    ADD FOREIGN KEY (trade_version_id,leg,period_no) REFERENCES irs_period;
CREATE TABLE irs_observation (
    trade_version_id uuid NOT NULL, leg text NOT NULL DEFAULT 'FLOAT' CHECK (leg='FLOAT'),
    period_no int NOT NULL, observation_no int NOT NULL CHECK (observation_no>0),
    index_id text NOT NULL, observation_date date NOT NULL, next_business_date date NOT NULL,
    applied_from date NOT NULL, applied_to date NOT NULL, due_at timestamptz NOT NULL,
    PRIMARY KEY (trade_version_id,period_no,observation_no),
    FOREIGN KEY (trade_version_id,index_id) REFERENCES irs_terms(trade_version_id,index_id),
    FOREIGN KEY (trade_version_id,leg,period_no) REFERENCES irs_period,
    CHECK (observation_date<=applied_from AND applied_from<applied_to AND applied_to<=next_business_date)
);
CREATE FUNCTION require_draft_terms() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND OLD.trade_version_id<>NEW.trade_version_id THEN
        RAISE EXCEPTION 'cannot reassign contract terms' USING ERRCODE='23514';
    END IF;
    IF (SELECT version_state FROM trade_version
        WHERE trade_version_id=CASE WHEN TG_OP='DELETE' THEN OLD.trade_version_id ELSE NEW.trade_version_id END
        FOR SHARE) <> 'DRAFT' THEN
        RAISE EXCEPTION 'contract terms are frozen' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER frozen_irs_terms BEFORE INSERT OR UPDATE OR DELETE ON irs_terms FOR EACH ROW EXECUTE FUNCTION require_draft_terms();
CREATE TRIGGER frozen_irs_period BEFORE INSERT OR UPDATE OR DELETE ON irs_period FOR EACH ROW EXECUTE FUNCTION require_draft_terms();
CREATE TRIGGER frozen_irs_observation BEFORE INSERT OR UPDATE OR DELETE ON irs_observation FOR EACH ROW EXECUTE FUNCTION require_draft_terms();
CREATE TRIGGER frozen_payment BEFORE INSERT OR UPDATE OR DELETE ON payment FOR EACH ROW EXECUTE FUNCTION require_draft_terms();

CREATE FUNCTION require_irs_schedule() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT count(DISTINCT leg) FROM irs_period WHERE trade_version_id=NEW.trade_version_id)<>2
        OR EXISTS (SELECT FROM irs_period p WHERE p.trade_version_id=NEW.trade_version_id
            AND (NOT EXISTS (SELECT FROM payment e WHERE (e.trade_version_id,e.leg,e.period_no)=
                           (p.trade_version_id,p.leg,p.period_no) AND e.payment_date=p.payment_date AND e.ccy=NEW.cf_ccy)
                OR (p.leg='FLOAT' AND NOT EXISTS (SELECT FROM irs_observation o WHERE
                    (o.trade_version_id,o.period_no)=(p.trade_version_id,p.period_no))))) THEN
        RAISE EXCEPTION 'IRS requires both coupon schedules, payments and observations' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER commit_irs BEFORE INSERT OR UPDATE OF version_state ON trade_version
    FOR EACH ROW WHEN (NEW.product='IRS' AND NEW.version_state='COMMITTED') EXECUTE FUNCTION require_irs_schedule();
CREATE UNIQUE INDEX irs_period_payment ON payment(trade_version_id,leg,period_no) WHERE leg IS NOT NULL;

ALTER TABLE artifact DROP CONSTRAINT artifact_check,
    ADD CHECK ((component_key IN ('JPY_DISCOUNT','SYN_ON_FORECAST') AND terminal_df IS NOT NULL AND parent_artifact_id IS NULL)
        OR (component_key='ISSUER_Z' AND annual_spread IS NOT NULL AND parent_artifact_id IS NOT NULL));

-- A priced observation belongs to a specific trial CF, contract observation
-- and either a frozen fixing member or an index forecast curve.
ALTER TABLE fixing_member ADD UNIQUE (fixing_set_id,fixing_version_id);
CREATE TABLE pv_observation (
    job_id uuid NOT NULL, attempt_id uuid NOT NULL, trade_id uuid NOT NULL, result_ccy text NOT NULL,
    event_key text NOT NULL, payment_no int NOT NULL, observation_no int NOT NULL,
    trade_version_id uuid NOT NULL, period_no int NOT NULL, rate finite_float NOT NULL,
    fixing_set_id uuid, fixing_version_id uuid, forecast_artifact_id uuid REFERENCES artifact,
    PRIMARY KEY (job_id,attempt_id,trade_id,result_ccy,event_key,payment_no,observation_no),
    FOREIGN KEY (job_id,attempt_id,trade_id,result_ccy,event_key,payment_no) REFERENCES pv_cf,
    FOREIGN KEY (trade_version_id,period_no,observation_no) REFERENCES irs_observation,
    FOREIGN KEY (fixing_set_id,fixing_version_id) REFERENCES fixing_member(fixing_set_id,fixing_version_id) MATCH FULL,
    CHECK (num_nonnulls(fixing_version_id,forecast_artifact_id)=1)
);

-- The amount's contract period, index key and market/fixing snapshot must
-- agree with the trial being priced, even if other versions exist for the trade.
CREATE FUNCTION validate_pv_observation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pv_cf cf JOIN payment p USING(trade_version_id,event_key,payment_no)
        JOIN irs_observation o USING(trade_version_id,leg,period_no)
        JOIN evaluation e ON e.job_id=cf.job_id JOIN context c USING(context_id)
        WHERE (cf.job_id,cf.attempt_id,cf.trade_id,cf.result_ccy,cf.event_key,cf.payment_no)=
              (NEW.job_id,NEW.attempt_id,NEW.trade_id,NEW.result_ccy,NEW.event_key,NEW.payment_no)
          AND (o.trade_version_id,o.period_no,o.observation_no)=
              (NEW.trade_version_id,NEW.period_no,NEW.observation_no)
          AND ((c.fixing_set_id=NEW.fixing_set_id AND EXISTS (
                SELECT FROM fixing_version v JOIN fixing_key k USING(fixing_key_id)
                WHERE v.fixing_version_id=NEW.fixing_version_id AND k.index_id=o.index_id
                  AND k.tenor='ON' AND k.observation_date=o.observation_date))
            OR EXISTS (SELECT FROM market_component mc WHERE mc.market_id=c.market_id
                       AND mc.component_key='SYN_ON_FORECAST' AND mc.artifact_id=NEW.forecast_artifact_id))
    ) THEN
        RAISE EXCEPTION 'observation does not belong to this coupon and context' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER check_pv_observation BEFORE INSERT OR UPDATE ON pv_observation
    FOR EACH ROW EXECUTE FUNCTION validate_pv_observation();
