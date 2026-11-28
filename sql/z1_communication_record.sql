-- The 14th layer, missing in Z1: data/communication_records (128 phone records).
-- Added to the Z1 database by scripts/add_communication_records.py with the same rules as Z1:
-- source id kept, document link by exact file_key with a resolution status, original date text kept.
-- Run again after every rebuild of Z1 (schema_z1.sql drops schema z1).

DROP TABLE IF EXISTS z1.communication_record;

CREATE TABLE z1.communication_record (
    id                    bigint   PRIMARY KEY,
    file_key              text     NOT NULL,
    document_id           bigint   REFERENCES z1.document(id),
    document_ref_status   text     NOT NULL CHECK (document_ref_status IN ('resolved', 'not_found')),
    dataset               text,
    record_type           text,
    call_date_raw         text,                 -- original text, e.g. '2005-03-15' or '03-15' (no year)
    call_date             date,                 -- only when the text is an exact ISO day
    call_date_status      text     NOT NULL CHECK (call_date_status IN ('missing', 'parsed', 'unparsed')),
    call_time             text,                 -- free text like '9:59 PM'
    duration_minutes      numeric,
    duration_seconds      integer,
    direction             text,
    location_code         text,
    location_resolved     text,
    number_called         text,
    destination           text,
    provider              text,
    account_name          text,
    billing_period_start  date,
    billing_period_end    date,
    charge                numeric,              -- exact decimal, NULL = unknown (not 0)
    rate_period           text,
    is_international      boolean,
    source_page           integer,
    extraction_model      text,
    extraction_confidence double precision,
    source_file_id        smallint NOT NULL REFERENCES z1.source_file(id),
    CHECK ((document_ref_status = 'resolved') = (document_id IS NOT NULL)),
    CHECK ((call_date_status = 'missing') = (call_date_raw IS NULL)),
    CHECK ((call_date_status = 'parsed') = (call_date IS NOT NULL))
);
