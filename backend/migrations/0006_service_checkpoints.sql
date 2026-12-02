CREATE TABLE IF NOT EXISTS service_checkpoints (
    thread_id VARCHAR(191) NOT NULL,
    namespace_hash VARCHAR(64) NOT NULL,
    checkpoint_id VARCHAR(64) NOT NULL,
    checkpoint_ns TEXT NOT NULL,
    parent_checkpoint_id VARCHAR(64) NULL,
    checkpoint_type VARCHAR(32) NOT NULL,
    checkpoint_blob LONGBLOB NOT NULL,
    metadata_type VARCHAR(32) NOT NULL,
    metadata_blob LONGBLOB NOT NULL,
    PRIMARY KEY (thread_id, namespace_hash, checkpoint_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS service_checkpoint_writes (
    thread_id VARCHAR(191) NOT NULL,
    namespace_hash VARCHAR(64) NOT NULL,
    checkpoint_id VARCHAR(64) NOT NULL,
    task_id VARCHAR(191) NOT NULL,
    write_index INT NOT NULL,
    task_path TEXT NOT NULL,
    channel TEXT NOT NULL,
    value_type VARCHAR(32) NOT NULL,
    value_blob LONGBLOB NOT NULL,
    PRIMARY KEY (thread_id, namespace_hash, checkpoint_id, task_id, write_index)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
