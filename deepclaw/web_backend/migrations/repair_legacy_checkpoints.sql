-- 修复历史 ORM 创建的空表。保留主键和索引，拒绝转换来历不明的检查点数据。
DO $repair$
DECLARE
    checkpoint_table regclass := to_regclass('checkpoints');
BEGIN
    IF checkpoint_table IS NULL THEN
        RETURN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = checkpoint_table AND attname = 'parent_checkpoint_id' AND NOT attisdropped
    ) THEN
        LOCK TABLE checkpoints IN ACCESS EXCLUSIVE MODE;
        IF (
            SELECT array_agg(attname::text || ':' || format_type(atttypid, atttypmod) ORDER BY attname)
            FROM pg_attribute WHERE attrelid = checkpoint_table AND attnum > 0 AND NOT attisdropped
        ) = ARRAY['checkpoint:json', 'checkpoint_id:character varying',
                  'checkpoint_ns:character varying', 'thread_id:character varying'] THEN
            IF EXISTS (SELECT 1 FROM checkpoints) THEN
                RAISE EXCEPTION '历史 ORM 检查点表已有记录，需确认数据格式后再迁移。';
            END IF;
            ALTER TABLE checkpoints
                ALTER COLUMN thread_id TYPE text,
                ALTER COLUMN checkpoint_ns TYPE text,
                ALTER COLUMN checkpoint_ns SET DEFAULT '',
                ALTER COLUMN checkpoint_id TYPE text,
                ALTER COLUMN checkpoint TYPE jsonb USING checkpoint::jsonb,
                ALTER COLUMN checkpoint SET NOT NULL,
                ADD COLUMN parent_checkpoint_id text,
                ADD COLUMN type text,
                ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}';
        END IF;
    END IF;

    PERFORM parent_checkpoint_id, type, metadata FROM checkpoints LIMIT 0;
END
$repair$;
