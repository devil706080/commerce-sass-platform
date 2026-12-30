ALTER TABLE {schema}.return_history
    DROP CONSTRAINT IF EXISTS return_history_stage_check,
    DROP CONSTRAINT IF EXISTS return_history_check,
    ADD CONSTRAINT return_history_stage_check CHECK (
        stage IN ('APPROVED','REJECTED','PICKED_UP','RECEIVED','INSPECTED','COMPLETED')
        OR (kind='replacement' AND stage IN ('WAITING_STOCK','REFUND_REQUESTED'))
    ),
    ADD CONSTRAINT return_history_check CHECK (
        (stage IN ('INSPECTED','COMPLETED','WAITING_STOCK','REFUND_REQUESTED')) = (disposition IS NOT NULL)
    );
