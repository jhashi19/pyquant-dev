CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;
CREATE DOMAIN amount_value AS numeric CHECK (VALUE NOT IN ('NaN','Infinity','-Infinity'));
CREATE DOMAIN finite_float AS double precision CHECK (VALUE NOT IN ('NaN','Infinity','-Infinity'));

CREATE TABLE reference_set (
 ref_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), set_key text NOT NULL, version_no int NOT NULL,
 valid_from timestamptz NOT NULL, valid_to timestamptz, published_at timestamptz,
 state text NOT NULL CHECK (state IN ('DRAFT','VALIDATED','PUBLISHED')),
 rules jsonb NOT NULL, reason text NOT NULL, UNIQUE(set_key,version_no), CHECK(valid_to>valid_from)
);
CREATE TABLE setting (
 setting_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), kind text NOT NULL CHECK(kind IN ('BUILD','PRICING','EXECUTION')),
 setting_key text NOT NULL, version_no int NOT NULL, ref_id uuid REFERENCES reference_set,
 state text NOT NULL CHECK(state IN ('DRAFT','PUBLISHED')), rules jsonb NOT NULL,
 reason text NOT NULL, published_at timestamptz, UNIQUE(kind,setting_key,version_no)
);
CREATE TABLE logic_version (
 logic_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), version text NOT NULL, git_sha text NOT NULL,
 dirty boolean NOT NULL, artifact_sha256 text NOT NULL, lock_sha256 text NOT NULL,
 UNIQUE(artifact_sha256,lock_sha256)
);
CREATE TABLE worker_runtime (
 worker_id uuid PRIMARY KEY, logic_id uuid NOT NULL REFERENCES logic_version, role text NOT NULL,
 last_seen_at timestamptz NOT NULL, stopped_at timestamptz
);
CREATE TABLE fixing_set (fixing_set_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), cutoff timestamptz NOT NULL);
CREATE TABLE trade_version (
 trade_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), trade_id uuid NOT NULL DEFAULT gen_random_uuid(),
 version_no int NOT NULL DEFAULT 1, version_state text NOT NULL DEFAULT 'DRAFT',
 product text NOT NULL CHECK(product='DISCOUNT_BOND'), side text CHECK(side IN ('BUY','SELL')),
 book_key text, issuer_key text, ref_id uuid REFERENCES reference_set, cf_ccy text, collateral_ccy text,
 csa_id text, payment_rule text, notional amount_value, redemption_amount amount_value, purchase_amount amount_value,
 trade_date date, settlement_date date, maturity_date date, effective_from timestamptz, committed_at timestamptz,
 draft_token uuid NOT NULL DEFAULT gen_random_uuid(), UNIQUE(trade_id,version_no), UNIQUE(trade_id,trade_version_id),
 CHECK ((version_state IN ('COMMITTED','SUPERSEDED') AND committed_at IS NOT NULL AND ref_id IS NOT NULL
   AND effective_from IS NOT NULL AND notional>0 AND redemption_amount>0 AND purchase_amount>0
   AND num_nonnulls(notional,redemption_amount,purchase_amount,trade_date,settlement_date,maturity_date,side,book_key,issuer_key,cf_ccy,collateral_ccy,payment_rule)=12
   AND trade_date<=settlement_date AND settlement_date<=maturity_date)
   OR (version_state IN ('DRAFT','DISCARDED') AND committed_at IS NULL))
);
CREATE TABLE trade_effective_slice (
 record_version_id uuid NOT NULL, trade_id uuid NOT NULL, terms_version_id uuid NOT NULL,
 valid_range tstzrange NOT NULL, FOREIGN KEY(trade_id,record_version_id) REFERENCES trade_version(trade_id,trade_version_id),
 FOREIGN KEY(trade_id,terms_version_id) REFERENCES trade_version(trade_id,trade_version_id),
 EXCLUDE USING gist(record_version_id WITH =,valid_range WITH &&)
);
CREATE TABLE payment (
 trade_version_id uuid NOT NULL REFERENCES trade_version, event_key text NOT NULL, payment_no int NOT NULL,
 unadjusted_date date NOT NULL, payment_date date NOT NULL, ccy text NOT NULL, amount amount_value NOT NULL,
 PRIMARY KEY(trade_version_id,event_key,payment_no)
);
CREATE TABLE operation_receipt (operation_id uuid PRIMARY KEY, request_hash text NOT NULL, http_status int NOT NULL, response jsonb NOT NULL);
CREATE TABLE audit (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, object_id uuid NOT NULL, event text NOT NULL,
 reason text NOT NULL, recorded_at timestamptz NOT NULL
);
CREATE INDEX audit_object ON audit(object_id,seq);

CREATE TABLE run (
 run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), kind text NOT NULL CHECK(kind IN ('IMPORT','BUILD','EVALUATION')),
 status text NOT NULL CHECK(status IN ('RECEIVED','VALIDATING','REJECTED','QUEUED','RUNNING','CANCEL_REQUESTED','CANCELLED','COMPLETED','COMPLETED_WITH_ERRORS','SUCCEEDED','PARTIAL','FAILED')),
 logic_id uuid REFERENCES logic_version, requested_at timestamptz NOT NULL, started_at timestamptz, ended_at timestamptz,
 current_attempt_id uuid, published_attempt_id uuid, lease_until timestamptz, attempt_no int NOT NULL DEFAULT 0,
 reason text, target_count int NOT NULL DEFAULT 0, success_count int NOT NULL DEFAULT 0, failed_count int NOT NULL DEFAULT 0,
 CHECK(published_attempt_id IS NULL OR (kind='EVALUATION' AND status IN ('COMPLETED','COMPLETED_WITH_ERRORS')))
);
CREATE INDEX queue ON run(kind,requested_at) WHERE status='QUEUED';
CREATE TABLE attempt (
 attempt_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), run_id uuid NOT NULL REFERENCES run, attempt_no int NOT NULL,
 worker_id uuid NOT NULL REFERENCES worker_runtime, started_at timestamptz NOT NULL, ended_at timestamptz, reason text,
 UNIQUE(run_id,attempt_no), UNIQUE(run_id,attempt_id)
);
ALTER TABLE run ADD FOREIGN KEY(run_id,current_attempt_id) REFERENCES attempt(run_id,attempt_id),
 ADD FOREIGN KEY(run_id,published_attempt_id) REFERENCES attempt(run_id,attempt_id);
CREATE TABLE import_batch (
 import_id uuid PRIMARY KEY REFERENCES run, market_date date NOT NULL, build_setting_id uuid NOT NULL REFERENCES setting,
 filename text NOT NULL, original bytea NOT NULL
);
CREATE TABLE import_row (
 import_id uuid NOT NULL REFERENCES import_batch, row_no int NOT NULL, raw_line text NOT NULL,
 issue jsonb, PRIMARY KEY(import_id,row_no)
);
CREATE TABLE quote_version (
 quote_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), import_id uuid NOT NULL, row_no int NOT NULL,
 quote_key text NOT NULL, raw_value text NOT NULL, raw_unit text NOT NULL, normalized_value amount_value NOT NULL,
 observed_at timestamptz NOT NULL, source text NOT NULL, FOREIGN KEY(import_id,row_no) REFERENCES import_row,
 UNIQUE(import_id,row_no), UNIQUE(quote_key,quote_version_id)
);
CREATE TABLE quote_decision (
 decision_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), quote_version_id uuid NOT NULL REFERENCES quote_version,
 decision text NOT NULL CHECK(decision IN ('ADOPT','EXCLUDE')), reason text NOT NULL, decided_at timestamptz NOT NULL,
 seq bigint GENERATED ALWAYS AS IDENTITY, UNIQUE(quote_version_id,decision_id)
);
CREATE TABLE market (
 market_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), parent_market_id uuid REFERENCES market, scope text NOT NULL, market_date date NOT NULL,
 ref_id uuid NOT NULL REFERENCES reference_set, build_setting_id uuid NOT NULL REFERENCES setting, build_logic_id uuid NOT NULL REFERENCES logic_version,
 fixing_set_id uuid NOT NULL REFERENCES fixing_set, observation_cutoff timestamptz NOT NULL, fixing_cutoff timestamptz NOT NULL,
 state text NOT NULL CHECK(state IN ('DRAFT','BUILDING','BUILD_FAILED','QA_PENDING','QA_FAILED','LOCKED','DISCARDED')),
 revision int NOT NULL DEFAULT 1, current_build_id uuid REFERENCES run, qa_id uuid,
 locked_at timestamptz, stopped_at timestamptz, stop_reason text, successor_market_id uuid REFERENCES market,
 CHECK ((state='LOCKED')=(locked_at IS NOT NULL)), CHECK(successor_market_id<>market_id)
);
CREATE TABLE market_quote (
 market_id uuid NOT NULL REFERENCES market, quote_key text NOT NULL, quote_version_id uuid NOT NULL, decision_id uuid NOT NULL,
 PRIMARY KEY(market_id,quote_key), FOREIGN KEY(quote_key,quote_version_id) REFERENCES quote_version(quote_key,quote_version_id),
 FOREIGN KEY(quote_version_id,decision_id) REFERENCES quote_decision(quote_version_id,decision_id)
);
CREATE TABLE build (
 build_attempt_id uuid PRIMARY KEY REFERENCES run, market_id uuid NOT NULL REFERENCES market, revision int NOT NULL, component_keys text[] NOT NULL
);
CREATE TABLE artifact (
 artifact_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), component_key text NOT NULL, build_attempt_id uuid NOT NULL REFERENCES build,
 parent_artifact_id uuid REFERENCES artifact, quote_version_id uuid NOT NULL REFERENCES quote_version, origin date NOT NULL, end_date date NOT NULL,
 terminal_df finite_float CHECK(terminal_df>0), annual_spread amount_value, iterations int,
 CHECK ((component_key='JPY_DISCOUNT' AND terminal_df IS NOT NULL AND parent_artifact_id IS NULL)
 OR (component_key='ISSUER_Z' AND annual_spread IS NOT NULL AND parent_artifact_id IS NOT NULL))
);
CREATE TABLE market_component (
 market_id uuid NOT NULL REFERENCES market, component_key text NOT NULL, artifact_id uuid NOT NULL REFERENCES artifact, PRIMARY KEY(market_id,component_key)
);
CREATE TABLE qa_run (
 qa_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), market_id uuid NOT NULL REFERENCES market, revision int NOT NULL, passed boolean NOT NULL
);
ALTER TABLE market ADD FOREIGN KEY(qa_id) REFERENCES qa_run;
CREATE TABLE qa_check (
 qa_id uuid NOT NULL REFERENCES qa_run, check_no int NOT NULL, artifact_id uuid NOT NULL REFERENCES artifact,
 input_value finite_float NOT NULL, model_value finite_float NOT NULL, residual finite_float NOT NULL,
 unit text NOT NULL, tolerance finite_float NOT NULL, severity text NOT NULL, passed boolean NOT NULL,
 ack_reason text, PRIMARY KEY(qa_id,check_no)
);

CREATE TABLE context (
 context_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), trade_set_id uuid NOT NULL DEFAULT gen_random_uuid(),
 market_id uuid NOT NULL REFERENCES market, fixing_set_id uuid NOT NULL REFERENCES fixing_set,
 ref_id uuid NOT NULL REFERENCES reference_set, pricing_setting_id uuid NOT NULL REFERENCES setting,
 execution_setting_id uuid NOT NULL REFERENCES setting, eval_logic_id uuid NOT NULL REFERENCES logic_version,
 valuation_date date NOT NULL, trade_as_of timestamptz NOT NULL, trade_record_cutoff timestamptz NOT NULL, market_cutoff timestamptz NOT NULL,
 fixing_cutoff timestamptz NOT NULL, ref_as_of timestamptz NOT NULL, report_ccy text, requested jsonb NOT NULL, resolved_at timestamptz NOT NULL
);
CREATE TABLE context_member (
 context_id uuid NOT NULL REFERENCES context, trade_id uuid NOT NULL, trade_version_id uuid NOT NULL,
 collateral_ccy text NOT NULL, PRIMARY KEY(context_id,trade_id), FOREIGN KEY(trade_id,trade_version_id) REFERENCES trade_version(trade_id,trade_version_id)
);
CREATE TABLE evaluation (
 job_id uuid PRIMARY KEY REFERENCES run, context_id uuid NOT NULL REFERENCES context, source_job_id uuid REFERENCES evaluation,
 operation text NOT NULL, request_key uuid NOT NULL, UNIQUE(operation,request_key)
);
CREATE UNIQUE INDEX submit_once ON evaluation(context_id) WHERE source_job_id IS NULL;
CREATE TABLE unit_result (
 job_id uuid NOT NULL REFERENCES evaluation, attempt_id uuid NOT NULL, trade_id uuid NOT NULL,
 trade_version_id uuid NOT NULL, result_ccy text NOT NULL, pv finite_float, diagnostic_code text,
 settlement_date date, clean finite_float, dirty finite_float, accrued finite_float,
 PRIMARY KEY(job_id,attempt_id,trade_id,result_ccy), FOREIGN KEY(job_id,attempt_id) REFERENCES attempt(run_id,attempt_id),
 FOREIGN KEY(trade_id,trade_version_id) REFERENCES trade_version(trade_id,trade_version_id),
 CHECK((pv IS NULL)=(diagnostic_code IS NOT NULL))
);
CREATE TABLE pv_cf (
 job_id uuid NOT NULL, attempt_id uuid NOT NULL, trade_id uuid NOT NULL, result_ccy text NOT NULL,
 trade_version_id uuid NOT NULL, event_key text NOT NULL, payment_no int NOT NULL,
 payment_date date NOT NULL, amount amount_value NOT NULL, discount_artifact_id uuid NOT NULL REFERENCES artifact,
 discount_factor finite_float NOT NULL, discounted_amount finite_float NOT NULL,
 PRIMARY KEY(job_id,attempt_id,trade_id,result_ccy,event_key,payment_no),
 FOREIGN KEY(job_id,attempt_id,trade_id,result_ccy) REFERENCES unit_result,
 FOREIGN KEY(trade_version_id,event_key,payment_no) REFERENCES payment
);
