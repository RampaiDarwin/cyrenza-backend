-- Migration 040 reversal — rollback utility for Remediation Phase 3.
--
-- When to run this file
-- =====================
-- NEVER in the normal course of operations. This SQL is the
-- break-glass rollback the Phase 3 plan required: if a critical bug
-- in the web-source provenance pipeline ships to production and we
-- need to revert the renderer + ingest code to the pre-Phase-3
-- state, web-sourced citations in ``artifact_provenance`` would
-- still be persisted and a renderer reading them would produce
-- broken output.
--
-- The deployed code path should be:
--   1. ``git revert`` the Phase 3 commit — renderer falls back to
--      vault-only appendix.
--   2. The renderer already filters on
--      ``source_type IS NULL OR source_type = 'vault'`` in the
--      rollback window, so web rows are harmless by default.
--   3. Only run THIS SQL on staging or as a last-resort production
--      surgery if the filter path itself fails and web rows must
--      be neutered at the data layer.
--
-- What this does
-- ==============
-- Sets ``source_type`` back to NULL for every row the Phase 3
-- pipeline tagged as ``'web'``. The ``provenance_detail`` JSONB
-- column stays intact (it's nullable and the pre-Phase-3 code will
-- simply ignore it). No rows are dropped — reversal must be
-- lossless so a forward-re-migration re-classifies the same rows.
--
-- Pre-flight checklist
-- ====================
--   * Snapshot ``artifact_provenance`` (dump the rows you're about
--     to touch) so any debugging post-rollback has the full record.
--   * Confirm no active ingest or synthesis worker holds a write
--     txn on ``artifact_provenance`` (``SELECT * FROM pg_stat_activity
--     WHERE query ILIKE '%artifact_provenance%'``).
--   * Run on staging first; expected row count should match the
--     count of web citations shipped since migration 040 landed.
--
-- Execution
-- =========
-- Wrap in a transaction so a mid-statement failure leaves no
-- partial state. Explicit COMMIT at the end; reviewer must uncomment.

BEGIN;

-- Safety gate — if there are zero web rows the script should exit
-- cleanly rather than rewrite nothing and raise suspicion.
SELECT COUNT(*) AS web_rows_to_reverse
FROM artifact_provenance
WHERE source_type = 'web';

-- The actual reversal. Only touches web rows; vault rows and legacy
-- (source_type IS NULL) rows are untouched.
UPDATE artifact_provenance
SET source_type = NULL
WHERE source_type = 'web';

-- Verify: no row should report source_type = 'web' after this.
SELECT COUNT(*) AS remaining_web_rows
FROM artifact_provenance
WHERE source_type = 'web';

-- IMPORTANT: the reviewer must uncomment the COMMIT below BEFORE
-- running this file in production. Leaving it rolled back by
-- default prevents an accidental ``psql -f`` from neutering web
-- citations.
-- COMMIT;

ROLLBACK;
