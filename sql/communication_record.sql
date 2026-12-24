-- The 14th layer: 128 phone records. Same rules as the other tables of Z1:
-- the source ID is kept, the link to the document has a status, the original date text is kept.

DROP TABLE IF EXISTS z1.communication_record;

CREATE TABLE z1.communication_record (
    id                    bigint PRIMARY KEY,
    file_key              text NOT NULL,
    document_id           bigint REFERENCES z1.document(id),
    document_ref_status   text NOT NULL CHECK (document_ref_status IN ('resolved', 'not_found')),
    dataset               text,
    record_type           text,
    call_date_raw         text,
    call_date             date,
    call_date_status      text NOT NULL CHECK (call_date_status IN ('missing', 'parsed', 'unparsed')),
    call_time             text,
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
    charge                numeric,
    rate_period           text,
    is_international      boolean,
    source_page           integer,
    extraction_model      text,
    extraction_confidence double precision
);
