-- شغّل كل مقطع على حدة في D1 Console قبل رفع تحديث العمل بلا إنترنت.
ALTER TABLE payments ADD COLUMN status TEXT NOT NULL DEFAULT 'applied';
ALTER TABLE payments ADD COLUMN review_reason TEXT;
ALTER TABLE payments ADD COLUMN recorded_offline INTEGER NOT NULL DEFAULT 0;
ALTER TABLE payments ADD COLUMN client_time TEXT;
ALTER TABLE payments ADD COLUMN resolved_note TEXT;
ALTER TABLE payments ADD COLUMN resolved_by TEXT;
ALTER TABLE payments ADD COLUMN resolved_at TEXT;

-- مفاتيح منع التكرار: إعادة إرسال العملية نفسها (بعد انقطاع) تُرجع النتيجة المحفوظة ولا تنفّذ العملية مرة ثانية
CREATE TABLE IF NOT EXISTS idempotency (
  tenant_id   TEXT NOT NULL,
  key         TEXT NOT NULL,
  user_id     TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  status      INTEGER NOT NULL DEFAULT 0,   -- 0 = قيد التنفيذ
  response    TEXT,
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (tenant_id, key)
);
CREATE INDEX IF NOT EXISTS idx_idem_created ON idempotency (created_at);
