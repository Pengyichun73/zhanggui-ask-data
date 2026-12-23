ALTER TABLE app_accounts
    ADD COLUMN avatar_preset VARCHAR(32) NOT NULL DEFAULT 'preset_0',
    ADD COLUMN avatar_object_key VARCHAR(255) NULL,
    ADD COLUMN avatar_updated_at DATETIME NULL;
