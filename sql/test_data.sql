-- Invented rows for step 6. They are inserted only into the test database z3_test.

-- default values, so that the rows below can be short
ALTER TABLE z1.document
    ALTER source_file_id SET DEFAULT 1, ALTER is_photo SET DEFAULT false,
    ALTER email_fields_status SET DEFAULT 'missing', ALTER source_created_at SET DEFAULT now();
ALTER TABLE z1.entity_mention ALTER source_file_id SET DEFAULT 1;
ALTER TABLE z1.chunk ALTER source_file_id SET DEFAULT 1, ALTER chunk_index DROP NOT NULL;
ALTER TABLE z1.event ALTER source_file_id SET DEFAULT 1, ALTER event_type SET DEFAULT 'meeting', ALTER track SET DEFAULT 'x';
ALTER TABLE z1.event_participant ALTER source_file_id SET DEFAULT 1;
ALTER TABLE z1.event_source ALTER source_file_id SET DEFAULT 1;
ALTER TABLE z1.financial_transaction ALTER source_file_id SET DEFAULT 1;
INSERT INTO z1.source_file VALUES (1, 'test', 'test', 'test');

-- Documents: all states of the date, the first and the last day of the window, a text of 500 and 501 characters.
INSERT INTO z1.document (id, file_key, dataset, document_type, date_raw, date_from, date_to, date_precision, date_status, full_text)
VALUES
    (1, '1.pdf', 'SetA', ' Letter ', '2005-03-10', '2005-03-10', '2005-03-10', 'day',   'parsed',   repeat('a', 501)),
    (2, '2.pdf', 'SetA', 'LETTER',   '10.3.2005',  '2005-03-10', '2005-03-10', 'day',   'parsed',   repeat('a', 500)),
    (3, '3.pdf', 'SetB', 'Email',    '2005-03',    '2005-03-01', '2005-03-31', 'month', 'parsed',   ''),
    (4, '4.pdf', 'SetB', NULL,       NULL,         NULL,         NULL,         NULL,    'missing',  'text'),
    (5, '5.pdf', 'SetB', 'Email',    'spring',     NULL,         NULL,         NULL,    'unparsed', 'text'),
    (6, '6.pdf', 'SetB', 'Email',    '1850-01-01', '1850-01-01', '1850-01-01', 'day',   'parsed',   'text'),
    (7, '7.pdf', 'SetA', 'Email',    '1900-01-01', '1900-01-01', '1900-01-01', 'day',   'parsed',   'text'),
    (8, '8.pdf', 'SetA', 'Email',    '2026-12-31', '2026-12-31', '2026-12-31', 'day',   'parsed',   'text');

-- Mentions: "alice smith" is written in four ways, "strasse" in two ways.
INSERT INTO z1.entity_mention (id, raw_document_id, document_id, document_ref_status, entity_type, value)
VALUES
    (1,  1, 1, 'resolved', 'person',       'Alice Smith'),
    (2,  1, 1, 'resolved', ' Person ',     '  ALICE   smith '),
    (3,  1, 1, 'resolved', 'PERSON',       'Ａｌｉｃｅ Smith'),          -- wide letters
    (4,  1, 1, 'resolved', 'organization', 'Alice Smith'),               -- another type = another value
    (5,  1, 1, 'resolved', 'location',     'Straße'),
    (6,  1, 1, 'resolved', 'location',     'STRASSE'),
    (7,  1, 1, 'resolved', 'date',         '2005'),                      -- this type is not supported
    (8,  1, 1, 'resolved', 'person',       '   '),                       -- nothing left after the normalization
    (9,  3, 3, 'resolved', 'person',       'alice smith'),
    (10, 4, 4, 'resolved', 'person',       'Alice Smith'),
    (11, 8, 8, 'resolved', 'person',       'Alice Smith'),
    (12, 99, NULL, 'not_found', 'person',  'Alice Smith');               -- the document does not exist

-- Document 2 has 35 different values, every value is there once.
INSERT INTO z1.entity_mention (id, raw_document_id, document_id, document_ref_status, entity_type, value)
SELECT 100 + n, 2, 2, 'resolved', 'person', 'Person ' || n FROM generate_series(1, 35) n;

-- Document 1 has 12 chunks: indexes 10 to 0 and one chunk without an index.
INSERT INTO z1.chunk (id, document_id, chunk_index, content)
SELECT n, 1, 11 - n, 'chunk' FROM generate_series(1, 11) n;
INSERT INTO z1.chunk (id, document_id, chunk_index, content) VALUES (12, 1, NULL, 'chunk');

INSERT INTO z1.event (id, headline, event_date, event_end_date)
VALUES
    (1, 'one day',                      '2005-03-10', NULL),
    (2, 'three days',                   '2005-03-08', '2005-03-10'),
    (3, 'ends before it starts',        '2005-03-10', '2005-03-09'),
    (4, 'without a start',              NULL,         '2005-03-10'),
    (5, 'the end is the same day',      '2005-03-11', '2005-03-11'),
    (6, 'the end is out of the window', '2005-03-10', '2027-01-05');

-- Event 1 has 21 participants and 25 sources, no source has an existing document. Event 3 has nothing.
INSERT INTO z1.event_participant (id, event_id, person_name, role)
SELECT n, 1, 'Person ' || n, 'guest' FROM generate_series(1, 21) n;
INSERT INTO z1.event_source (id, event_id, file_key, document_ref_status)
SELECT n, 1, 'missing ' || n, 'not_found' FROM generate_series(1, 25) n;
INSERT INTO z1.event_source (id, event_id, file_key, document_id, document_ref_status)
VALUES (30, 2, '1.pdf', 1, 'resolved'), (31, 5, '1.pdf', 1, 'resolved');

-- Transactions: zero, a negative amount and missing values. In March: 10.10 + 0.20 - 10.30 = exactly 0.00
INSERT INTO z1.financial_transaction (id, file_key, document_id, document_ref_status, dataset, transaction_date, amount, currency, merchant_category)
VALUES
    (1, '1.pdf', 1, 'resolved',  'SetA', '2005-03-10', 10.10,  'USD', 'food'),
    (2, '1.pdf', 1, 'resolved',  'SetA', '2005-03-31', 0.20,   'USD', 'food'),
    (3, '1.pdf', 1, 'resolved',  'SetA', '2005-03-15', -10.30, 'USD', 'food'),
    (4, '1.pdf', 1, 'resolved',  'SetA', '2005-03-20', NULL,   'USD', 'food'),
    (5, '1.pdf', 1, 'resolved',  'SetA', '2005-04-01', NULL,   'USD', 'food'),
    (6, 'x.pdf', NULL, 'not_found', 'SetB', NULL,      0,      'USD', NULL),
    (7, 'x.pdf', NULL, 'not_found', NULL, '2005-03-10', 5,     'EUR', 'food'),
    (8, '2.pdf', 2, 'resolved',  'SetA', '2005-03-10', 1,      'EUR', 'food');
