CREATE TABLE IF NOT EXISTS measurements (
    sensor_id    VARCHAR(64)      NOT NULL,
    measured_at  TIMESTAMPTZ      NOT NULL,
    sensor_type  VARCHAR(16)      NOT NULL,
    value        DOUBLE PRECISION NOT NULL,
    unit         VARCHAR(16)      NOT NULL,
    raw_value    DOUBLE PRECISION NOT NULL,
    raw_unit     VARCHAR(16)      NOT NULL,
    delta        DOUBLE PRECISION,
    status       VARCHAR(16)      NOT NULL,
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    message_id   VARCHAR(64)      NOT NULL,
    processed_at TIMESTAMPTZ      NOT NULL DEFAULT now(),
    PRIMARY KEY (sensor_id, measured_at)
);

ALTER TABLE measurements ADD COLUMN IF NOT EXISTS object_key VARCHAR(256);
