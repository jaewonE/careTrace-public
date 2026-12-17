-- 판 3: 채팅 답에서 쓴 도구와 상태.
-- tools: [{"name", "label", "input", "ok"}], status: done | error
ALTER TABLE chat_message ADD COLUMN tools TEXT NOT NULL DEFAULT '[]';
ALTER TABLE chat_message ADD COLUMN status TEXT NOT NULL DEFAULT 'done';
