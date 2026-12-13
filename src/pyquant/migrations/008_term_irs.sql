-- Append columns so pre-migration ON writers can still omit them.
ALTER TABLE irs_terms DROP CONSTRAINT irs_terms_tenor_check,
    ADD CHECK (tenor IN ('ON','3M')),
    ADD COLUMN stub_rate_rule text,
    ADD CHECK (stub_rate_rule IS NULL OR
        (tenor IS NOT DISTINCT FROM '3M' AND stub_rate_rule='REGULAR_TENOR')),
    ADD UNIQUE (trade_version_id,index_id,tenor);

ALTER TABLE irs_observation DROP CONSTRAINT irs_observation_check,
    ADD COLUMN tenor text NOT NULL DEFAULT 'ON' CHECK (tenor IN ('ON','3M')),
    ADD COLUMN index_value_date date,
    ADD COLUMN index_maturity_date date,
    ADD FOREIGN KEY (trade_version_id,index_id,tenor)
        REFERENCES irs_terms(trade_version_id,index_id,tenor),
    ADD CHECK (applied_from<applied_to AND (
        (tenor='ON' AND index_value_date IS NULL AND index_maturity_date IS NULL
            AND observation_date<=applied_from AND applied_to<=next_business_date)
        OR (tenor='3M' AND observation_no=1
            AND index_value_date IS NOT NULL AND index_maturity_date IS NOT NULL
            AND observation_date<next_business_date AND next_business_date<index_value_date
            AND index_value_date=applied_from AND index_value_date<index_maturity_date)));

-- 006 already checks both legs and complete observation coverage. Together
-- with observation_no=1 this gives one reset per term coupon.
CREATE OR REPLACE FUNCTION require_irs_schedule() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    t irs_terms%ROWTYPE;
    ref jsonb;
    s jsonb;
    a date;
    b date;
    roll int;
    regular boolean;
BEGIN
    PERFORM validate_irs_schedule(NEW.trade_version_id,NEW.cf_ccy);
    SELECT * INTO STRICT t FROM irs_terms WHERE trade_version_id=NEW.trade_version_id;
    SELECT rules INTO STRICT ref FROM reference_set WHERE ref_id=NEW.ref_id;
    IF ref->'index_conventions'->t.index_id->>'tenor' IS DISTINCT FROM t.tenor THEN
        RAISE EXCEPTION 'IRS index and tenor do not match reference' USING ERRCODE='23514';
    END IF;
    IF t.tenor='3M' THEN
        s := t.float_schedule;
        IF ref->'coupon_rules'->(s->>'rule_key')->>'day_count' IS DISTINCT FROM 'ACT/360'
           OR ref->'coupon_rules'->(t.fixed_schedule->>'rule_key')->>'day_count' IS DISTINCT FROM 'ACT/360'
           OR s->>'start' IS NULL OR s->>'end' IS NULL
           OR coalesce(s->>'frequency','') NOT IN ('TERM','3M') THEN
            RAISE EXCEPTION 'invalid term IRS schedule' USING ERRCODE='23514';
        END IF;
        a := (s->>'start')::date;
        b := (s->>'end')::date;
        IF s->>'frequency'='TERM' THEN
            regular := b=(a+interval '3 months')::date OR EXISTS (
                SELECT FROM irs_observation WHERE trade_version_id=NEW.trade_version_id
                AND applied_to=index_maturity_date);
        ELSE
            -- Compare the unadjusted endpoints to the roll grid, including
            -- clipped month ends. A long stub also ends off the regular grid.
            roll := CASE WHEN s->>'roll_day'='EOM' THEN 31
                ELSE coalesce((s->>'roll_day')::int,
                    extract(day FROM CASE WHEN s->>'stub' LIKE '%INITIAL' THEN b ELSE a END)::int) END;
            regular := (extract(month FROM b)-extract(month FROM a))::int % 3=0
                AND extract(day FROM a)=least(roll,extract(day FROM date_trunc('month',a)+interval '1 month - 1 day'))
                AND extract(day FROM b)=least(roll,extract(day FROM date_trunc('month',b)+interval '1 month - 1 day'));
        END IF;
        IF NOT regular AND t.stub_rate_rule IS NULL THEN
            RAISE EXCEPTION '3M stub requires a rate rule' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

ALTER TABLE artifact DROP CONSTRAINT artifact_check,
    ADD CHECK ((component_key IN ('JPY_DISCOUNT','SYN_ON_FORECAST','SYN_TERM_3M_FORECAST')
        AND terminal_df IS NOT NULL AND parent_artifact_id IS NULL)
        OR (component_key='ISSUER_Z' AND annual_spread IS NOT NULL AND parent_artifact_id IS NOT NULL));

CREATE OR REPLACE FUNCTION validate_pv_observation() RETURNS trigger LANGUAGE plpgsql AS $$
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
                  AND k.tenor=o.tenor AND k.observation_date=o.observation_date))
            OR EXISTS (SELECT FROM market_component mc JOIN artifact a USING(artifact_id,component_key)
                       WHERE mc.market_id=c.market_id
                       AND mc.artifact_id=NEW.forecast_artifact_id
                       AND (o.index_id,o.tenor,mc.component_key) IN (
                           ('SYN-ON','ON','SYN_ON_FORECAST'),
                           ('SYN-TERM','3M','SYN_TERM_3M_FORECAST'))))
    ) THEN
        RAISE EXCEPTION 'observation does not belong to this coupon and context' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
