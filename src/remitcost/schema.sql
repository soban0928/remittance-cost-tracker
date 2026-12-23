-- Money is stored as whole fils (AED x 100) and rates as PKR per AED x 1,000,000.
-- Dates are 'YYYY-MM-DD' when the source gives only a date, otherwise UTC 'YYYY-MM-DDTHH:MM:SSZ'.

CREATE TABLE providers (
  provider_id  TEXT PRIMARY KEY,
  name         TEXT NOT NULL UNIQUE,
  category     TEXT NOT NULL CHECK (category IN
                 ('bank', 'exchange_house', 'money_transfer_operator', 'app')),
  is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1)),
  UNIQUE (provider_id, is_synthetic)
) STRICT;

CREATE TABLE import_batches (
  batch_id       INTEGER PRIMARY KEY,
  file_sha256    TEXT NOT NULL UNIQUE,
  file_name      TEXT NOT NULL,
  data_kind      TEXT NOT NULL CHECK (data_kind IN ('synthetic', 'survey', 'manual')),
  is_synthetic   INTEGER NOT NULL CHECK (is_synthetic = (data_kind = 'synthetic')),
  source_name    TEXT NOT NULL,
  source_url     TEXT NOT NULL,
  licence        TEXT NOT NULL,
  attribution    TEXT NOT NULL,
  notes          TEXT NOT NULL,
  retrieved_on   TEXT NOT NULL,
  imported_at    TEXT NOT NULL,
  rows_read      INTEGER NOT NULL DEFAULT 0,
  rows_inserted  INTEGER NOT NULL DEFAULT 0,
  rows_duplicate INTEGER NOT NULL DEFAULT 0,
  rows_rejected  INTEGER NOT NULL DEFAULT 0,
  CHECK (rows_read = rows_inserted + rows_duplicate + rows_rejected),
  UNIQUE (batch_id, is_synthetic)
) STRICT;

CREATE TABLE reference_rates (
  reference_id INTEGER PRIMARY KEY,
  source_name  TEXT NOT NULL,
  as_of        TEXT NOT NULL CHECK (length(as_of) IN (10, 20)),
  rate_e6      INTEGER NOT NULL CHECK (rate_e6 > 0),
  is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1)),
  UNIQUE (source_name, as_of, rate_e6),
  UNIQUE (reference_id, is_synthetic)
) STRICT;

-- One source has one rate at one instant. A date alone may cover several readings.
CREATE UNIQUE INDEX ux_reference_instant
  ON reference_rates (source_name, as_of) WHERE length(as_of) = 20;

CREATE TABLE observations (
  observation_id  INTEGER PRIMARY KEY,
  provider_id     TEXT NOT NULL,
  batch_id        INTEGER NOT NULL,
  reference_id    INTEGER,                                    -- NULL: none recorded
  is_synthetic    INTEGER NOT NULL,
  observed_at     TEXT NOT NULL CHECK (length(observed_at) IN (10, 20)),
  observed_on     TEXT NOT NULL GENERATED ALWAYS AS (         -- date in Dubai (UTC+4)
                    CASE length(observed_at) WHEN 10 THEN observed_at
                    ELSE date(observed_at, '+4 hours') END) STORED,
  amount_fils     INTEGER NOT NULL CHECK (amount_fils > 0),   -- as stated by the source
  fee_fils        INTEGER CHECK (fee_fils >= 0),              -- NULL: unknown, never zero
  fee_mode        TEXT NOT NULL CHECK (fee_mode IN ('added', 'deducted')),
  quoted_rate_e6  INTEGER NOT NULL CHECK (quoted_rate_e6 > 0),
  payment_method  TEXT NOT NULL CHECK (payment_method IN
                    ('cash', 'bank_account', 'debit_card', 'credit_card', 'multiple', 'unknown')),
  delivery_method TEXT NOT NULL CHECK (delivery_method IN
                    ('bank_deposit', 'cash_pickup', 'mobile_wallet')),
  source_ref      TEXT NOT NULL DEFAULT '',                   -- row id in the source, if any
  reported_markup_bp INTEGER,                                 -- the source's own figures, in
  reported_cost_bp   INTEGER,                                 -- hundredths of a % of principal
  CHECK (fee_mode = 'added' OR fee_fils IS NULL OR fee_fils < amount_fils),
  UNIQUE (provider_id, observed_at, amount_fils, fee_mode, payment_method, delivery_method),
  FOREIGN KEY (provider_id, is_synthetic)  REFERENCES providers (provider_id, is_synthetic),
  FOREIGN KEY (batch_id, is_synthetic)     REFERENCES import_batches (batch_id, is_synthetic),
  FOREIGN KEY (reference_id, is_synthetic) REFERENCES reference_rates (reference_id, is_synthetic)
) STRICT;

CREATE INDEX ix_observations_batch_date ON observations (batch_id, observed_on);

CREATE TABLE quality_issues (
  issue_id   INTEGER PRIMARY KEY,
  batch_id   INTEGER NOT NULL REFERENCES import_batches (batch_id),
  row_number INTEGER NOT NULL,                                -- line in the CSV; header is 1
  code       TEXT NOT NULL,
  field      TEXT NOT NULL,
  detail     TEXT NOT NULL,
  UNIQUE (batch_id, row_number, code, field)
) STRICT;
