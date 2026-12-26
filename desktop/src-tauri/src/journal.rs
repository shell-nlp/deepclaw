use std::sync::Mutex;

use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde_json::Value;

use crate::permissions::is_approval_mode;
use crate::protocol::{is_terminal, ExecuteTask, LocalTask, Policy, TaskEvent};

pub struct Journal {
    connection: Mutex<Connection>,
}

fn tail_chars(text: &str, limit: usize) -> String {
    let count = text.chars().count();
    if count <= limit {
        return text.to_string();
    }
    text.chars().skip(count - limit).collect()
}

impl Journal {
    pub fn open(filename: &std::path::Path) -> Result<Self, String> {
        let connection = Connection::open(filename).map_err(|error| error.to_string())?;
        connection
            .execute_batch(
                "PRAGMA journal_mode=WAL;\
                 CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);\
                 CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0);\
                 CREATE TABLE IF NOT EXISTS events (task_id TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(task_id,seq));",
            )
            .map_err(|error| error.to_string())?;
        Ok(Self {
            connection: Mutex::new(connection),
        })
    }

    pub fn get_json(&self, key: &str) -> Option<Value> {
        let connection = self.connection.lock().unwrap();
        let row: Option<String> = connection
            .query_row(
                "SELECT value FROM settings WHERE key=?",
                params![key],
                |row| row.get(0),
            )
            .optional()
            .ok()
            .flatten();
        row.and_then(|text| serde_json::from_str(&text).ok())
    }

    pub fn set_json(&self, key: &str, value: &Value) -> Result<(), String> {
        let text = serde_json::to_string(value).map_err(|error| error.to_string())?;
        let connection = self.connection.lock().unwrap();
        connection
            .execute(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                params![key, text],
            )
            .map_err(|error| error.to_string())?;
        Ok(())
    }

    pub fn get_string(&self, key: &str) -> Option<String> {
        self.get_json(key)
            .and_then(|value| value.as_str().map(str::to_string))
    }

    pub fn set_string(&self, key: &str, value: Option<&str>) -> Result<(), String> {
        match value {
            Some(text) => self.set_json(key, &Value::String(text.to_string())),
            None => self.set_json(key, &Value::Null),
        }
    }

    pub fn policy(&self) -> Policy {
        self.get_json("policy")
            .and_then(|value| serde_json::from_value::<Policy>(value).ok())
            .unwrap_or_default()
    }

    pub fn set_policy(&self, policy: &Policy) -> Result<(), String> {
        let value = serde_json::to_value(policy).map_err(|error| error.to_string())?;
        self.set_json("policy", &value)
    }

    pub fn task(&self, id: &str) -> Option<LocalTask> {
        let connection = self.connection.lock().unwrap();
        let body: Option<String> = connection
            .query_row("SELECT body FROM tasks WHERE id=?", params![id], |row| {
                row.get(0)
            })
            .optional()
            .ok()
            .flatten();
        body.and_then(|text| serde_json::from_str(&text).ok())
    }

    pub fn tasks(&self) -> Vec<LocalTask> {
        let connection = self.connection.lock().unwrap();
        let mut statement = connection
            .prepare("SELECT body FROM tasks ORDER BY rowid DESC LIMIT 50")
            .expect("prepare tasks");
        let rows = statement
            .query_map([], |row| row.get::<_, String>(0))
            .expect("query tasks");
        rows.filter_map(|row| row.ok())
            .filter_map(|text| serde_json::from_str::<LocalTask>(&text).ok())
            .collect()
    }

    pub fn active(&self) -> Vec<LocalTask> {
        let connection = self.connection.lock().unwrap();
        let mut statement = connection
            .prepare("SELECT body FROM tasks ORDER BY rowid")
            .expect("prepare active");
        let rows = statement
            .query_map([], |row| row.get::<_, String>(0))
            .expect("query active");
        rows.filter_map(|row| row.ok())
            .filter_map(|text| serde_json::from_str::<LocalTask>(&text).ok())
            .filter(|task| !is_terminal(&task.status))
            .collect()
    }

    pub fn insert(&self, task: &ExecuteTask, automatic: bool) -> bool {
        let local = LocalTask {
            task: task.clone(),
            status: if automatic {
                "queued"
            } else {
                "awaiting_approval"
            }
            .to_string(),
            output: String::new(),
            result: None,
            approval: Some(if automatic { "automatic" } else { "manual" }.to_string()),
        };
        let body = match serde_json::to_string(&local) {
            Ok(text) => text,
            Err(_) => return false,
        };
        let connection = self.connection.lock().unwrap();
        connection
            .execute(
                "INSERT OR IGNORE INTO tasks(id,body) VALUES (?,?)",
                params![task.task_id, body],
            )
            .map(|changes| changes > 0)
            .unwrap_or(false)
    }

    pub fn event(
        &self,
        id: &str,
        status: &str,
        output: &str,
        result: Option<Value>,
    ) -> Result<TaskEvent, String> {
        let mut connection = self.connection.lock().unwrap();
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(|error| error.to_string())?;
        let (seq, body): (i64, String) = transaction
            .query_row(
                "SELECT seq,body FROM tasks WHERE id=?",
                params![id],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )
            .map_err(|_| "任务不存在".to_string())?;
        let mut task: LocalTask = serde_json::from_str(&body).map_err(|error| error.to_string())?;
        let sequence = seq + 1;
        let event = TaskEvent {
            kind: "task_event".to_string(),
            task_id: id.to_string(),
            sequence,
            status: status.to_string(),
            output: output.to_string(),
            result: result.clone(),
        };
        task.status = status.to_string();
        task.output = tail_chars(&format!("{}{}", task.output, output), 131072);
        task.result = result;
        let updated = serde_json::to_string(&task).map_err(|error| error.to_string())?;
        transaction
            .execute(
                "UPDATE tasks SET seq=?,body=? WHERE id=?",
                params![sequence, updated, id],
            )
            .map_err(|error| error.to_string())?;
        let event_body = serde_json::to_string(&event).map_err(|error| error.to_string())?;
        transaction
            .execute(
                "INSERT INTO events VALUES (?,?,?)",
                params![id, sequence, event_body],
            )
            .map_err(|error| error.to_string())?;
        transaction.commit().map_err(|error| error.to_string())?;
        Ok(event)
    }

    pub fn pending(&self) -> Vec<TaskEvent> {
        let connection = self.connection.lock().unwrap();
        let mut statement = connection
            .prepare("SELECT body FROM events ORDER BY rowid LIMIT 256")
            .expect("prepare pending");
        let rows = statement
            .query_map([], |row| row.get::<_, String>(0))
            .expect("query pending");
        rows.filter_map(|row| row.ok())
            .filter_map(|text| serde_json::from_str::<TaskEvent>(&text).ok())
            .collect()
    }

    pub fn ack(&self, id: &str, sequence: i64) -> Result<(), String> {
        let connection = self.connection.lock().unwrap();
        connection
            .execute(
                "DELETE FROM events WHERE task_id=? AND seq<=?",
                params![id, sequence],
            )
            .map_err(|error| error.to_string())?;
        Ok(())
    }

    /// 每次启动关闭权限，并隔离重启前的任务。
    pub fn boot(&self) -> Policy {
        let mut policy = self.policy();
        if !is_approval_mode(&policy.approval_mode) {
            policy.approval_mode = "confirm".to_string();
        }
        policy.enabled = false;
        policy.revision += 1;
        let _ = self.set_policy(&policy);
        for task in self.active() {
            let status = if task.status == "running" {
                "uncertain"
            } else {
                "cancelled"
            };
            let _ = self.event(
                &task.task.task_id,
                status,
                "",
                Some(serde_json::json!({ "message": "客户端已重启，未重新执行，请核对已有操作结果" })),
            );
        }
        policy
    }
}
