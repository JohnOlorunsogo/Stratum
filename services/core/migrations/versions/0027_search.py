"""Words of projects, tasks and comments, to find them by.

There is no index on them. Row security decides first which rows may be read, so the database would
not use one. The words are prepared here instead, which makes reading all of one organization
quick enough until there is a search engine.
"""

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE EXTENSION unaccent SCHEMA kit;

    -- For any language: words as they are, without case and accents
    CREATE TEXT SEARCH CONFIGURATION kit.words (COPY = pg_catalog.simple);
    ALTER TEXT SEARCH CONFIGURATION kit.words
      ALTER MAPPING FOR word, numword WITH kit.unaccent, simple;

    -- Letters and digits only, so an address or a path is found by any of its parts
    CREATE FUNCTION kit.bare(said text) RETURNS text
      LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
      RETURN btrim(regexp_replace(normalize(said, NFC), '[^[:alnum:]]+', ' ', 'g'));

    CREATE FUNCTION kit.words_of(said text) RETURNS tsvector
      LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
      RETURN to_tsvector('kit.words'::regconfig, kit.bare(said));

    -- All of the words, the last of which may be unfinished
    CREATE FUNCTION kit.sought(typed text) RETURNS tsquery
      LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
      RETURN CASE kit.bare(typed) WHEN '' THEN ''::tsquery
        ELSE to_tsquery('kit.words'::regconfig, replace(kit.bare(typed), ' ', ' & ') || ':*') END;

    -- What a rich text says, without the names of its parts and the addresses of its links
    CREATE FUNCTION kit.said(doc jsonb) RETURNS text
      LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
      RETURN (SELECT string_agg(part #>> '{}', ' ') FROM
        jsonb_path_query(doc, 'strict $.** ? (@.type == "text").text') AS part);

    ALTER TABLE work.project ADD COLUMN words tsvector NOT NULL GENERATED ALWAYS AS (
      setweight(kit.words_of(code || ' ' || name), 'A')
      || setweight(kit.words_of(description), 'B')) STORED;
    ALTER TABLE work.task ADD COLUMN words tsvector NOT NULL GENERATED ALWAYS AS (
      setweight(kit.words_of(title), 'A')
      || setweight(kit.words_of(coalesce(kit.said(description), '')), 'B')) STORED;
    ALTER TABLE collaboration.comment ADD COLUMN words tsvector NOT NULL GENERATED ALWAYS AS (
      kit.words_of(coalesce(kit.said(body), ''))) STORED;
    """)


def downgrade() -> None:
    op.execute("""
    ALTER TABLE collaboration.comment DROP COLUMN words;
    ALTER TABLE work.task DROP COLUMN words;
    ALTER TABLE work.project DROP COLUMN words;
    DROP FUNCTION kit.said, kit.sought, kit.words_of, kit.bare;
    DROP TEXT SEARCH CONFIGURATION kit.words;
    DROP EXTENSION unaccent;
    """)
