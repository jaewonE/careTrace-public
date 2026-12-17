-- 결석 기록에 종류 칸. 옛 기록은 모두 결석('absent')으로 본다. 가정보육은 'home'.
ALTER TABLE absence ADD COLUMN kind TEXT NOT NULL DEFAULT 'absent';
