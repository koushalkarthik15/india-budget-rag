CREATE TABLE sources (
 file_id TEXT PRIMARY KEY, issued TEXT NOT NULL, state TEXT NOT NULL,
 appendix TEXT NOT NULL, sheet TEXT NOT NULL, sha256 TEXT UNIQUE NOT NULL, url TEXT NOT NULL
);
CREATE TABLE facts (
 state TEXT NOT NULL, fy TEXT NOT NULL, sector TEXT NOT NULL, stage TEXT NOT NULL,
 inr BIGINT NOT NULL CHECK(inr >= 0), crore TEXT NOT NULL, status TEXT NOT NULL, lineage TEXT NOT NULL,
 PRIMARY KEY(state,fy,sector,stage)
);
CREATE TABLE components (
 file_id TEXT REFERENCES sources(file_id) NOT NULL, cell TEXT NOT NULL,
 state TEXT NOT NULL, fy TEXT NOT NULL, sector TEXT NOT NULL, stage TEXT NOT NULL,
 item TEXT NOT NULL, appendix TEXT NOT NULL, raw TEXT NOT NULL, kind TEXT NOT NULL, inr BIGINT NOT NULL,
 PRIMARY KEY(file_id,cell),
 UNIQUE(state,fy,sector,stage,appendix,item),
 FOREIGN KEY(state,fy,sector,stage) REFERENCES facts(state,fy,sector,stage)
);
CREATE VIEW reconciliation AS
 SELECT f.state,f.fy,f.sector,f.stage,f.inr-COALESCE(SUM(c.inr),0) AS delta
 FROM facts f LEFT JOIN components c USING(state,fy,sector,stage)
 GROUP BY f.state,f.fy,f.sector,f.stage,f.inr;
