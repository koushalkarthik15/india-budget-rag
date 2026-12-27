-- Run with psql from repository root. Never overwrite an existing schema.
\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA budget_rbi_v1;
SET LOCAL search_path TO budget_rbi_v1;
\ir ../scraper/finance.sql
\copy sources(file_id,issued,state,appendix,sheet,sha256,url) FROM 'data/phase4/rbi-v1/sources.csv' CSV HEADER
\copy facts(state,fy,sector,stage,inr,crore,status,lineage) FROM 'data/phase4/rbi-v1/facts.csv' CSV HEADER
\copy components(file_id,cell,state,fy,stage,item,sector,appendix,raw,kind,inr) FROM 'data/phase4/rbi-v1/components.csv' CSV HEADER
DO $$
BEGIN
 IF (SELECT COUNT(*) FROM sources) <> 16 OR (SELECT COUNT(*) FROM facts) <> 54
    OR (SELECT COUNT(*) FROM components) <> 144
    OR EXISTS(SELECT FROM reconciliation WHERE delta <> 0) THEN
    RAISE EXCEPTION 'Financial snapshot reconciliation failed';
 END IF;
END $$;
COMMIT;
