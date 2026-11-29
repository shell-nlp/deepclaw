-- PostgreSQL 初始结构快照。LangGraph 索引在发布维护窗口内使用事务型建索引。

CREATE TABLE IF NOT EXISTS accesstokenrecord (
	id SERIAL NOT NULL, 
	user_id VARCHAR NOT NULL, 
	token_hash VARCHAR NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	last_used_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_accesstokenrecord_token_hash ON accesstokenrecord (token_hash);

CREATE INDEX IF NOT EXISTS ix_accesstokenrecord_user_id ON accesstokenrecord (user_id);

CREATE TABLE IF NOT EXISTS agui_run_events (
	id SERIAL NOT NULL, 
	run_id VARCHAR NOT NULL, 
	event_id INTEGER NOT NULL, 
	frame VARCHAR NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_agui_run_event UNIQUE (run_id, event_id)
);

CREATE INDEX IF NOT EXISTS ix_agui_run_events_event_id ON agui_run_events (event_id);

CREATE INDEX IF NOT EXISTS ix_agui_run_events_expires_at ON agui_run_events (expires_at);

CREATE INDEX IF NOT EXISTS ix_agui_run_events_run_id ON agui_run_events (run_id);

CREATE TABLE IF NOT EXISTS agui_runs (
	run_id VARCHAR NOT NULL, 
	thread_id VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	agent_id VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	input_json JSON, 
	last_event_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	error VARCHAR, 
	PRIMARY KEY (run_id)
);

CREATE INDEX IF NOT EXISTS ix_agui_runs_agent_id ON agui_runs (agent_id);

CREATE INDEX IF NOT EXISTS ix_agui_runs_expires_at ON agui_runs (expires_at);

CREATE INDEX IF NOT EXISTS ix_agui_runs_owner_agent_updated ON agui_runs (owner_user_id, agent_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_runs_owner_updated ON agui_runs (owner_user_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_runs_owner_user_id ON agui_runs (owner_user_id);

CREATE INDEX IF NOT EXISTS ix_agui_runs_status ON agui_runs (status);

CREATE INDEX IF NOT EXISTS ix_agui_runs_thread_id ON agui_runs (thread_id);

CREATE TABLE IF NOT EXISTS agui_threads (
	thread_id VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	agent_id VARCHAR NOT NULL, 
	title VARCHAR, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (thread_id)
);

CREATE INDEX IF NOT EXISTS ix_agui_threads_agent_id ON agui_threads (agent_id);

CREATE INDEX IF NOT EXISTS ix_agui_threads_expires_at ON agui_threads (expires_at);

CREATE INDEX IF NOT EXISTS ix_agui_threads_owner_agent_updated ON agui_threads (owner_user_id, agent_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_threads_owner_updated ON agui_threads (owner_user_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_threads_owner_user_id ON agui_threads (owner_user_id);

CREATE TABLE IF NOT EXISTS authuser (
	id SERIAL NOT NULL, 
	user_id VARCHAR NOT NULL, 
	username VARCHAR, 
	email VARCHAR, 
	display_name VARCHAR(64), 
	password_hash VARCHAR NOT NULL, 
	role VARCHAR NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	failed_login_attempts INTEGER NOT NULL, 
	locked_until TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_authuser_email ON authuser (email);

CREATE UNIQUE INDEX IF NOT EXISTS ix_authuser_user_id ON authuser (user_id);

CREATE UNIQUE INDEX IF NOT EXISTS ix_authuser_username ON authuser (username);

CREATE TABLE IF NOT EXISTS channel_bindings (
	id SERIAL NOT NULL, 
	channel VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	manager_user_id VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	display_name VARCHAR, 
	credentials JSON, 
	config JSON, 
	runtime_state JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_channel_bindings_channel ON channel_bindings (channel);

CREATE INDEX IF NOT EXISTS ix_channel_bindings_manager_user_id ON channel_bindings (manager_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_bindings_owner_user_id ON channel_bindings (owner_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_bindings_status ON channel_bindings (status);

CREATE TABLE IF NOT EXISTS channel_jobs (
	id VARCHAR NOT NULL, 
	session_key VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	manager_user_id VARCHAR NOT NULL, 
	payload JSON NOT NULL, 
	run_id VARCHAR NOT NULL, 
	thread_id VARCHAR, 
	user_id VARCHAR, 
	last_event_id VARCHAR, 
	text VARCHAR NOT NULL, 
	execution_status VARCHAR NOT NULL, 
	delivery_status VARCHAR NOT NULL, 
	reply_id VARCHAR, 
	error VARCHAR, 
	attempts INTEGER NOT NULL, 
	next_attempt_at FLOAT NOT NULL, 
	created_at FLOAT NOT NULL, 
	updated_at FLOAT NOT NULL, 
	resolved_by VARCHAR, 
	resolved_at FLOAT, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_delivery_status ON channel_jobs (delivery_status);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_execution_status ON channel_jobs (execution_status);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_manager_user_id ON channel_jobs (manager_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_next_attempt_at ON channel_jobs (next_attempt_at);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_owner_user_id ON channel_jobs (owner_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_jobs_session_key ON channel_jobs (session_key);

CREATE TABLE IF NOT EXISTS channel_leases (
	key VARCHAR NOT NULL, 
	owner VARCHAR NOT NULL, 
	expires_at FLOAT NOT NULL, 
	PRIMARY KEY (key)
);

CREATE INDEX IF NOT EXISTS ix_channel_leases_expires_at ON channel_leases (expires_at);

CREATE TABLE IF NOT EXISTS channel_message_records (
	id SERIAL NOT NULL, 
	channel VARCHAR NOT NULL, 
	message_id VARCHAR NOT NULL, 
	channel_conversation_id VARCHAR NOT NULL, 
	channel_user_id VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	error VARCHAR, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_channel_message UNIQUE (channel, message_id)
);

CREATE INDEX IF NOT EXISTS ix_channel_message_records_channel ON channel_message_records (channel);

CREATE INDEX IF NOT EXISTS ix_channel_message_records_channel_conversation_id ON channel_message_records (channel_conversation_id);

CREATE INDEX IF NOT EXISTS ix_channel_message_records_channel_user_id ON channel_message_records (channel_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_message_records_message_id ON channel_message_records (message_id);

CREATE TABLE IF NOT EXISTS channel_runtime_states (
	id SERIAL NOT NULL, 
	channel VARCHAR NOT NULL, 
	state_key VARCHAR NOT NULL, 
	data JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_channel_runtime_state UNIQUE (channel, state_key)
);

CREATE INDEX IF NOT EXISTS ix_channel_runtime_states_channel ON channel_runtime_states (channel);

CREATE INDEX IF NOT EXISTS ix_channel_runtime_states_state_key ON channel_runtime_states (state_key);

CREATE TABLE IF NOT EXISTS channel_sessions (
	id SERIAL NOT NULL, 
	channel VARCHAR NOT NULL, 
	channel_conversation_id VARCHAR NOT NULL, 
	channel_user_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	manager_user_id VARCHAR NOT NULL, 
	binding_id INTEGER, 
	session_id VARCHAR NOT NULL, 
	reply_mode VARCHAR NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_channel_session UNIQUE (channel, channel_conversation_id, channel_user_id)
);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_binding_id ON channel_sessions (binding_id);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_channel ON channel_sessions (channel);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_channel_conversation_id ON channel_sessions (channel_conversation_id);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_channel_user_id ON channel_sessions (channel_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_manager_user_id ON channel_sessions (manager_user_id);

CREATE UNIQUE INDEX IF NOT EXISTS ix_channel_sessions_session_id ON channel_sessions (session_id);

CREATE INDEX IF NOT EXISTS ix_channel_sessions_user_id ON channel_sessions (user_id);

CREATE TABLE IF NOT EXISTS channel_users (
	id SERIAL NOT NULL, 
	channel VARCHAR NOT NULL, 
	channel_user_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	display_name VARCHAR, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_channel_user UNIQUE (channel, channel_user_id)
);

CREATE INDEX IF NOT EXISTS ix_channel_users_channel ON channel_users (channel);

CREATE INDEX IF NOT EXISTS ix_channel_users_channel_user_id ON channel_users (channel_user_id);

CREATE INDEX IF NOT EXISTS ix_channel_users_user_id ON channel_users (user_id);

CREATE TABLE IF NOT EXISTS chat_file_retention (
	owner VARCHAR(128) NOT NULL, 
	retention_days INTEGER, 
	PRIMARY KEY (owner)
);

CREATE TABLE IF NOT EXISTS chat_files (
	id VARCHAR(32) NOT NULL, 
	owner VARCHAR(128) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	extension VARCHAR(8) NOT NULL, 
	size INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	favorite BOOLEAN NOT NULL, 
	returned_at TIMESTAMP WITHOUT TIME ZONE, 
	deleting BOOLEAN NOT NULL, 
	content_sha256 VARCHAR(64), 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_chat_files_owner ON chat_files (owner);
CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_files_content ON chat_files (owner, extension, size, content_sha256) WHERE content_sha256 IS NOT NULL AND NOT deleting;

CREATE TABLE IF NOT EXISTS cron_jobs (
	id SERIAL NOT NULL, 
	name VARCHAR NOT NULL, 
	cron_expression VARCHAR NOT NULL, 
	command VARCHAR NOT NULL, 
	description VARCHAR, 
	enabled BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_cron_jobs_name ON cron_jobs (name);

CREATE TABLE IF NOT EXISTS device_pairings (
	code_hash VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	expires_at FLOAT NOT NULL, 
	used BOOLEAN NOT NULL, 
	PRIMARY KEY (code_hash)
);

CREATE TABLE IF NOT EXISTS device_tasks (
	id VARCHAR NOT NULL, 
	device_id VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	tool_call_id VARCHAR NOT NULL, 
	thread_id VARCHAR NOT NULL, 
	operation VARCHAR NOT NULL, 
	arguments JSON NOT NULL, 
	revision INTEGER NOT NULL, 
	status VARCHAR NOT NULL, 
	output VARCHAR NOT NULL, 
	sequence INTEGER NOT NULL, 
	result JSON, 
	cancel_requested BOOLEAN NOT NULL, 
	created_at FLOAT NOT NULL, 
	expires_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_device_tasks_device_id ON device_tasks (device_id);

CREATE INDEX IF NOT EXISTS ix_device_tasks_owner_user_id ON device_tasks (owner_user_id);

CREATE INDEX IF NOT EXISTS ix_device_tasks_status ON device_tasks (status);

CREATE INDEX IF NOT EXISTS ix_device_tasks_tool_call_id ON device_tasks (tool_call_id);

CREATE TABLE IF NOT EXISTS devices (
	id VARCHAR NOT NULL, 
	owner_user_id VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	platform VARCHAR NOT NULL, 
	token_hash VARCHAR NOT NULL, 
	revoked BOOLEAN NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	revision INTEGER NOT NULL, 
	capabilities JSON NOT NULL, 
	roots JSON NOT NULL, 
	connection_id VARCHAR, 
	last_seen FLOAT NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_devices_owner_user_id ON devices (owner_user_id);

CREATE UNIQUE INDEX IF NOT EXISTS ix_devices_token_hash ON devices (token_hash);

CREATE TABLE IF NOT EXISTS knowledge_base_documents (
	document_id VARCHAR NOT NULL, 
	knowledge_base_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	file_name VARCHAR NOT NULL, 
	display_name VARCHAR NOT NULL, 
	content_type VARCHAR NOT NULL, 
	file_size INTEGER NOT NULL, 
	chunk_count INTEGER NOT NULL, 
	storage_path VARCHAR NOT NULL, 
	created_at VARCHAR NOT NULL, 
	updated_at VARCHAR NOT NULL, 
	PRIMARY KEY (document_id)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_base_documents_display_name ON knowledge_base_documents (display_name);

CREATE INDEX IF NOT EXISTS ix_knowledge_base_documents_file_name ON knowledge_base_documents (file_name);

CREATE INDEX IF NOT EXISTS ix_knowledge_base_documents_knowledge_base_id ON knowledge_base_documents (knowledge_base_id);

CREATE INDEX IF NOT EXISTS ix_knowledge_base_documents_user_id ON knowledge_base_documents (user_id);

CREATE TABLE IF NOT EXISTS knowledge_bases (
	knowledge_base_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	description VARCHAR NOT NULL, 
	passage_index VARCHAR NOT NULL, 
	document_count INTEGER NOT NULL, 
	chunk_count INTEGER NOT NULL, 
	created_at VARCHAR NOT NULL, 
	updated_at VARCHAR NOT NULL, 
	PRIMARY KEY (knowledge_base_id)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_bases_name ON knowledge_bases (name);

CREATE INDEX IF NOT EXISTS ix_knowledge_bases_passage_index ON knowledge_bases (passage_index);

CREATE INDEX IF NOT EXISTS ix_knowledge_bases_user_id ON knowledge_bases (user_id);

CREATE TABLE IF NOT EXISTS knowledge_upload_tasks (
	task_id VARCHAR NOT NULL, 
	knowledge_base_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	file_name VARCHAR NOT NULL, 
	content_type VARCHAR NOT NULL, 
	file_size INTEGER NOT NULL, 
	content_key VARCHAR(129), 
	storage_path VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	error VARCHAR NOT NULL, 
	document_id VARCHAR NOT NULL, 
	created_at VARCHAR NOT NULL, 
	updated_at VARCHAR NOT NULL, 
	PRIMARY KEY (task_id)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_upload_tasks_knowledge_base_id ON knowledge_upload_tasks (knowledge_base_id);

CREATE INDEX IF NOT EXISTS ix_knowledge_upload_tasks_status ON knowledge_upload_tasks (status);

CREATE INDEX IF NOT EXISTS ix_knowledge_upload_tasks_user_id ON knowledge_upload_tasks (user_id);

CREATE TABLE IF NOT EXISTS model_catalog (
	id INTEGER NOT NULL, 
	revision INTEGER NOT NULL, 
	configuration JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS rbac_catalog_roles (
	id VARCHAR(128) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	description VARCHAR(512) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS rbac_policy_revision (
	id INTEGER NOT NULL, 
	revision INTEGER NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS rbac_policy_rules (
	id SERIAL NOT NULL, 
	subject VARCHAR NOT NULL, 
	path VARCHAR NOT NULL, 
	action VARCHAR NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_rbac_policy_rules_action ON rbac_policy_rules (action);

CREATE INDEX IF NOT EXISTS ix_rbac_policy_rules_path ON rbac_policy_rules (path);

CREATE INDEX IF NOT EXISTS ix_rbac_policy_rules_subject ON rbac_policy_rules (subject);

CREATE TABLE IF NOT EXISTS rbac_role_rules (
	id SERIAL NOT NULL, 
	child VARCHAR NOT NULL, 
	parent VARCHAR NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_rbac_role_rules_child ON rbac_role_rules (child);

CREATE INDEX IF NOT EXISTS ix_rbac_role_rules_parent ON rbac_role_rules (parent);

CREATE TABLE IF NOT EXISTS scheduled_task_runs (
	id VARCHAR NOT NULL, 
	job_id VARCHAR NOT NULL, 
	owner VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	status VARCHAR NOT NULL, 
	scheduled_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	lease_until TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITHOUT TIME ZONE, 
	read_at TIMESTAMP WITHOUT TIME ZONE, 
	message TEXT, 
	filename VARCHAR, 
	file_registered BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_scheduled_runs_owner_finished ON scheduled_task_runs (owner, finished_at);

CREATE INDEX IF NOT EXISTS ix_scheduled_runs_status_lease ON scheduled_task_runs (status, lease_until);

CREATE INDEX IF NOT EXISTS ix_scheduled_task_runs_job_id ON scheduled_task_runs (job_id);

CREATE TABLE IF NOT EXISTS scheduled_tasks (
	id VARCHAR NOT NULL, 
	owner VARCHAR NOT NULL, 
	settings JSON NOT NULL, 
	next_at TIMESTAMP WITHOUT TIME ZONE, 
	lease_until TIMESTAMP WITHOUT TIME ZONE, 
	revision VARCHAR NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_scheduled_tasks_due ON scheduled_tasks (next_at, lease_until);

CREATE INDEX IF NOT EXISTS ix_scheduled_tasks_owner ON scheduled_tasks (owner);

CREATE INDEX IF NOT EXISTS ix_agui_runs_owner_updated ON agui_runs (owner_user_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_runs_owner_agent_updated ON agui_runs (owner_user_id, agent_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_threads_owner_updated ON agui_threads (owner_user_id, updated_at);

CREATE INDEX IF NOT EXISTS ix_agui_threads_owner_agent_updated ON agui_threads (owner_user_id, agent_id, updated_at);

CREATE UNIQUE INDEX IF NOT EXISTS uq_knowledge_upload_content ON knowledge_upload_tasks (user_id, knowledge_base_id, file_size, content_key) WHERE content_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS checkpoint_migrations (
    v INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE IF NOT EXISTS checkpoint_blobs (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    blob BYTEA,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);

CREATE TABLE IF NOT EXISTS checkpoint_writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    type TEXT,
    blob BYTEA NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

ALTER TABLE checkpoint_blobs ALTER COLUMN blob DROP not null;

SELECT 1;

CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints(thread_id);

CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx ON checkpoint_blobs(thread_id);

CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx ON checkpoint_writes(thread_id);

ALTER TABLE checkpoint_writes ADD COLUMN IF NOT EXISTS task_path TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS store_migrations (v INTEGER PRIMARY KEY);

CREATE TABLE IF NOT EXISTS store (
    -- 'prefix' represents the doc's 'namespace'
    prefix text NOT NULL,
    key text NOT NULL,
    value jsonb NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (prefix, key)
);

-- For faster lookups by prefix
CREATE INDEX IF NOT EXISTS store_prefix_idx ON store USING btree (prefix text_pattern_ops);

-- Add expires_at column to store table
ALTER TABLE store
ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE,
ADD COLUMN IF NOT EXISTS ttl_minutes INT;

-- Add indexes for efficient TTL sweeping
CREATE INDEX IF NOT EXISTS idx_store_expires_at ON store (expires_at)
WHERE expires_at IS NOT NULL;

INSERT INTO checkpoint_migrations (v) VALUES (0), (1), (2), (3), (4), (5), (6), (7), (8), (9) ON CONFLICT (v) DO NOTHING;

INSERT INTO store_migrations (v) VALUES (0), (1), (2), (3) ON CONFLICT (v) DO NOTHING;
