CREATE TABLE audition_rounds (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    recordings jsonb NOT NULL CHECK (jsonb_typeof(recordings) = 'array'),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE audition_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    round_id uuid NOT NULL REFERENCES audition_rounds(id),
    kind text NOT NULL CHECK (kind IN ('measurement','booking')),
    payload jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audition_events_round ON audition_events (round_id, id);
