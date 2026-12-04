ALTER TABLE run DROP CONSTRAINT run_kind_check,
    ADD CHECK (kind IN ('IMPORT','FIXING_IMPORT','BUILD','EVALUATION'));
ALTER TABLE run ADD UNIQUE (run_id,kind);
CREATE TABLE fixing_import_batch (
    import_id uuid PRIMARY KEY,
    kind text GENERATED ALWAYS AS ('FIXING_IMPORT'::text) STORED,
    ref_id uuid NOT NULL REFERENCES reference_set,
    filename text NOT NULL, original bytea NOT NULL,
    FOREIGN KEY (import_id,kind) REFERENCES run(run_id,kind)
);
CREATE TABLE fixing_import_row (
    import_id uuid NOT NULL REFERENCES fixing_import_batch,
    row_no integer NOT NULL CHECK (row_no >= 2), raw_line text NOT NULL,
    index_id text, tenor text, observation_date date, raw_value text, raw_unit text,
    normalized_value amount_value, published_at timestamptz, source text, issue jsonb,
    PRIMARY KEY (import_id,row_no)
);
CREATE TRIGGER frozen_fixing_import BEFORE UPDATE OR DELETE ON fixing_import_batch
    FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER frozen_fixing_row BEFORE UPDATE OR DELETE ON fixing_import_row
    FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TABLE fixing_key (
    fixing_key_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    index_id text NOT NULL, tenor text NOT NULL, observation_date date NOT NULL,
    current_version_id uuid, UNIQUE (index_id,tenor,observation_date)
);
CREATE TABLE fixing_version (
    fixing_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    fixing_key_id uuid NOT NULL REFERENCES fixing_key, version_no int NOT NULL CHECK (version_no > 0),
    previous_version_id uuid, ref_id uuid NOT NULL REFERENCES reference_set,
    state text NOT NULL DEFAULT 'DRAFT' CHECK (state IN ('DRAFT','CONFIRMED','SUPERSEDED','DISCARDED')),
    draft_token uuid DEFAULT gen_random_uuid(),
    source_kind text NOT NULL CHECK (source_kind IN ('CSV','MANUAL')), source text NOT NULL CHECK (btrim(source)<>''),
    import_id uuid, row_no integer, raw_value text NOT NULL,
    raw_unit text NOT NULL CHECK (raw_unit IN ('%','bp','decimal')), normalized_value amount_value NOT NULL,
    published_at timestamptz NOT NULL, recorded_at timestamptz NOT NULL, confirmed_at timestamptz,
    reason text NOT NULL DEFAULT '', discard_reason text,
    UNIQUE (fixing_key_id,version_no), UNIQUE (fixing_key_id,fixing_version_id),
    FOREIGN KEY (fixing_key_id,previous_version_id) REFERENCES fixing_version(fixing_key_id,fixing_version_id),
    FOREIGN KEY (import_id,row_no) REFERENCES fixing_import_row MATCH FULL,
    CHECK ((source_kind='CSV') = (import_id IS NOT NULL)),
    CHECK (previous_version_id <> fixing_version_id AND (previous_version_id IS NULL OR btrim(reason)<>'')),
    CHECK ((state='DRAFT') = (draft_token IS NOT NULL)),
    CHECK ((state IN ('CONFIRMED','SUPERSEDED')) = (confirmed_at IS NOT NULL)),
    CHECK (confirmed_at >= published_at AND confirmed_at >= recorded_at),
    CHECK ((state='DISCARDED') = (discard_reason IS NOT NULL) AND btrim(discard_reason)<>'')
);
ALTER TABLE fixing_key ADD FOREIGN KEY (fixing_key_id,current_version_id)
    REFERENCES fixing_version(fixing_key_id,fixing_version_id) DEFERRABLE INITIALLY DEFERRED;
CREATE UNIQUE INDEX fixing_current ON fixing_version(fixing_key_id) WHERE state='CONFIRMED';
CREATE UNIQUE INDEX fixing_import_occupied ON fixing_version(import_id,row_no) WHERE state<>'DISCARDED';
CREATE INDEX fixing_history ON fixing_version(fixing_key_id,confirmed_at DESC,version_no DESC)
    WHERE confirmed_at IS NOT NULL;
CREATE TRIGGER stable_fixing_key BEFORE UPDATE ON fixing_key FOR EACH ROW
    WHEN ((to_jsonb(OLD)-'current_version_id')<>(to_jsonb(NEW)-'current_version_id'))
    EXECUTE FUNCTION reject_change();
CREATE FUNCTION check_current_fixing() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT current_version_id FROM fixing_key WHERE fixing_key_id=NEW.fixing_key_id)
       IS DISTINCT FROM (SELECT fixing_version_id FROM fixing_version
                         WHERE fixing_key_id=NEW.fixing_key_id AND state='CONFIRMED') THEN
        RAISE EXCEPTION 'current fixing must reference the confirmed version' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER current_fixing_at_commit AFTER INSERT OR UPDATE ON fixing_key
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_current_fixing();

-- The parent serializes competing confirmations. A correction replaces the current
-- pointer and supersedes its predecessor in the same transaction as the new version.
CREATE FUNCTION fixing_transition() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE current_id uuid;
BEGIN
    IF TG_OP='INSERT' AND NEW.state='DRAFT' THEN
        SELECT current_version_id INTO STRICT current_id FROM fixing_key
            WHERE fixing_key_id=NEW.fixing_key_id FOR UPDATE;
        IF current_id IS DISTINCT FROM NEW.previous_version_id THEN
            RAISE EXCEPTION 'stale previous fixing version' USING ERRCODE='23514';
        END IF;
        IF NEW.source_kind='CSV' AND NOT EXISTS (
            SELECT FROM fixing_import_row r JOIN fixing_import_batch b USING(import_id)
            JOIN fixing_key k ON (k.index_id,k.tenor,k.observation_date)=(r.index_id,r.tenor,r.observation_date)
            WHERE (r.import_id,r.row_no)=(NEW.import_id,NEW.row_no) AND k.fixing_key_id=NEW.fixing_key_id
              AND (b.ref_id,r.raw_value,r.raw_unit,r.normalized_value,r.published_at,r.source)=
                  (NEW.ref_id,NEW.raw_value,NEW.raw_unit,NEW.normalized_value,NEW.published_at,NEW.source)
        ) THEN
            RAISE EXCEPTION 'fixing differs from its import row' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    ELSIF TG_OP='UPDATE' THEN
        IF OLD.state='CONFIRMED' AND NEW.state='SUPERSEDED'
            AND (to_jsonb(NEW)-'state')=(to_jsonb(OLD)-'state')
            AND NOT EXISTS (SELECT FROM fixing_key WHERE current_version_id=OLD.fixing_version_id)
        THEN RETURN NEW; END IF;
        IF OLD.state='DRAFT' AND NEW.state IN ('CONFIRMED','DISCARDED')
            AND (to_jsonb(NEW)-ARRAY['state','confirmed_at','discard_reason','draft_token'])
                =(to_jsonb(OLD)-ARRAY['state','confirmed_at','discard_reason','draft_token']) THEN
            IF NEW.state='CONFIRMED' THEN
                SELECT current_version_id INTO current_id FROM fixing_key
                    WHERE fixing_key_id=NEW.fixing_key_id FOR UPDATE;
                IF current_id IS DISTINCT FROM NEW.previous_version_id OR EXISTS (
                    SELECT FROM fixing_version WHERE fixing_version_id=current_id
                      AND (version_no>=NEW.version_no OR confirmed_at>NEW.confirmed_at)
                ) THEN
                    RAISE EXCEPTION 'stale previous fixing version' USING ERRCODE='23514';
                END IF;
                UPDATE fixing_key SET current_version_id=NEW.fixing_version_id WHERE fixing_key_id=NEW.fixing_key_id;
                UPDATE fixing_version SET state='SUPERSEDED' WHERE fixing_version_id=current_id;
            END IF;
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'invalid fixing version transition' USING ERRCODE='23514';
END;
$$;
CREATE TRIGGER fixing_transition BEFORE INSERT OR UPDATE OR DELETE ON fixing_version
    FOR EACH ROW EXECUTE FUNCTION fixing_transition();

CREATE FUNCTION fixings_at(cutoff timestamptz) RETURNS SETOF fixing_version LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT DISTINCT ON (fixing_key_id) v.* FROM fixing_version v
    WHERE published_at<=cutoff AND recorded_at<=cutoff AND confirmed_at<=cutoff
    ORDER BY fixing_key_id,confirmed_at DESC,version_no DESC;
END;

-- Legacy inserts create sealed, empty snapshots. New nonempty snapshots are
-- assembled and sealed within a single transaction.
ALTER TABLE fixing_set ADD sealed boolean NOT NULL DEFAULT true;
CREATE TABLE fixing_member (
    fixing_set_id uuid NOT NULL REFERENCES fixing_set, fixing_key_id uuid NOT NULL,
    fixing_version_id uuid NOT NULL, PRIMARY KEY (fixing_set_id,fixing_key_id),
    FOREIGN KEY (fixing_key_id,fixing_version_id) REFERENCES fixing_version(fixing_key_id,fixing_version_id)
);
CREATE FUNCTION insert_fixing_member() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s fixing_set;
BEGIN
    SELECT * INTO STRICT s FROM fixing_set WHERE fixing_set_id=NEW.fixing_set_id FOR UPDATE;
    IF s.sealed OR NOT EXISTS (SELECT FROM fixings_at(s.cutoff) v
        WHERE v.fixing_key_id=NEW.fixing_key_id AND v.fixing_version_id=NEW.fixing_version_id) THEN
        RAISE EXCEPTION 'sealed snapshot or ineligible fixing' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER eligible_member BEFORE INSERT ON fixing_member FOR EACH ROW EXECUTE FUNCTION insert_fixing_member();
CREATE TRIGGER frozen_member BEFORE UPDATE OR DELETE ON fixing_member FOR EACH ROW EXECUTE FUNCTION reject_change();
CREATE TRIGGER freeze_fixing_set BEFORE UPDATE ON fixing_set FOR EACH ROW
    WHEN (OLD.sealed OR NOT NEW.sealed OR NEW.cutoff<>OLD.cutoff OR NEW.fixing_set_id<>OLD.fixing_set_id)
    EXECUTE FUNCTION reject_change();
CREATE FUNCTION require_sealed_set() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM fixing_set WHERE fixing_set_id=NEW.fixing_set_id AND NOT sealed) THEN
        RAISE EXCEPTION 'incomplete fixing snapshot' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER seal_at_commit AFTER INSERT ON fixing_set DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (NOT NEW.sealed) EXECUTE FUNCTION require_sealed_set();

-- Pin the construction snapshot even if the market draft later changes its inputs.
ALTER TABLE build ADD fixing_set_id uuid REFERENCES fixing_set;
UPDATE build b SET fixing_set_id=m.fixing_set_id FROM market m WHERE m.market_id=b.market_id;
ALTER TABLE build ALTER COLUMN fixing_set_id SET NOT NULL;
CREATE FUNCTION capture_build_fixings() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT fixing_set_id INTO STRICT NEW.fixing_set_id FROM market WHERE market_id=NEW.market_id FOR SHARE;
    RETURN NEW;
END;
$$;
CREATE TRIGGER capture_build_fixings BEFORE INSERT ON build FOR EACH ROW EXECUTE FUNCTION capture_build_fixings();
CREATE TRIGGER frozen_build_fixings BEFORE UPDATE OF fixing_set_id ON build
    FOR EACH ROW WHEN (NEW.fixing_set_id<>OLD.fixing_set_id) EXECUTE FUNCTION reject_change();
