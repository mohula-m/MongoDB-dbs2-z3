-- Helper schema z3 for the SQL checks. The tables of schema z1 are not changed.

DROP SCHEMA IF EXISTS z3 CASCADE;
CREATE SCHEMA z3;

-- the same logical ID as in MongoDB: z3.make_id('doc', 12345) -> doc:00000000000000012345
CREATE FUNCTION z3.make_id(name text, number bigint) RETURNS text
LANGUAGE sql IMMUTABLE
RETURN name || ':' || lpad(number::text, 20, '0');

-- and back: doc:00000000000000012345 -> 12345
CREATE FUNCTION z3.id_number(id text) RETURNS bigint
LANGUAGE sql IMMUTABLE
RETURN split_part(id, ':', 2)::bigint;

-- filled by step1_prepare_postgres.py: original text -> normalized text
CREATE TABLE z3.value_map (entity_type text, original text, value_id text, type text, text text);
CREATE TABLE z3.doc_type_map (original text PRIMARY KEY, doc_type text);
