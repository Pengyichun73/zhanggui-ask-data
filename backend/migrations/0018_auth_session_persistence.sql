ALTER TABLE app_login_sessions
    ADD COLUMN last_seen_at DATETIME NULL,
    ADD COLUMN absolute_expires_at DATETIME NULL;
