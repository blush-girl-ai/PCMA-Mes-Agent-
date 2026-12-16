-- ============================================================
-- 华尔 PCBA MES · AI 会话持久层（PostgreSQL 16）
-- 库：mes_agent（容器初始化时由 POSTGRES_DB 创建）
-- 用途：LangGraph 检查点 + 会话语义记忆（简历/PRD 口径：
--       会话与检查点存 PostgreSQL，业务数据仍在 MySQL）
-- 说明：AI 服务启动时也会自动建表（init_checkpoint_db /
--       init_memory_table），本文件用于全新环境的显式初始化与审阅。
-- ============================================================

-- LangGraph 检查点主表（每 thread 保留最近 50 条，7 天 TTL 由服务端清理）
CREATE TABLE IF NOT EXISTS ai_agent_checkpoints (
  thread_id varchar(64) NOT NULL,
  checkpoint_ns varchar(255) NOT NULL DEFAULT '',
  checkpoint_id varchar(36) NOT NULL,
  parent_checkpoint_id varchar(36) DEFAULT NULL,
  checkpoint_type varchar(16) NOT NULL DEFAULT 'msgpack',
  checkpoint bytea NOT NULL,
  metadata_type varchar(16) NOT NULL DEFAULT 'msgpack',
  metadata bytea NOT NULL,
  step int DEFAULT 0,
  source varchar(16) DEFAULT '',
  create_time timestamp(3) DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);
CREATE INDEX IF NOT EXISTS idx_ckpt_time ON ai_agent_checkpoints (create_time);

-- LangGraph pending writes（失败/调度写入，负 idx 允许覆盖）
CREATE TABLE IF NOT EXISTS ai_agent_checkpoint_writes (
  thread_id varchar(64) NOT NULL,
  checkpoint_ns varchar(255) NOT NULL DEFAULT '',
  checkpoint_id varchar(36) NOT NULL,
  task_id varchar(36) NOT NULL,
  idx int NOT NULL,
  channel varchar(255) NOT NULL,
  type varchar(16) NOT NULL DEFAULT 'msgpack',
  value bytea NOT NULL,
  task_path varchar(255) NOT NULL DEFAULT '',
  create_time timestamp(3) DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

-- 会话语义记忆（设备/异常/工单/结论四类事实，注入预算 900 字）
CREATE TABLE IF NOT EXISTS ai_agent_session_memory (
  session_id varchar(64) PRIMARY KEY,
  user_id varchar(50) NOT NULL DEFAULT 'default',
  turn_count int NOT NULL DEFAULT 0,
  summary_text varchar(2000) NOT NULL DEFAULT '',
  devices jsonb,
  anomalies jsonb,
  work_orders jsonb,
  conclusions jsonb,
  last_intent varchar(32),
  last_agents varchar(255),
  update_time timestamp DEFAULT CURRENT_TIMESTAMP,
  expire_time timestamp
);
CREATE INDEX IF NOT EXISTS idx_mem_expire ON ai_agent_session_memory (expire_time);
