-- 판 6: 보육일지 새 판(날짜별 v14·주간 weekly2 v3, 2026-11-14).
-- 1) 이어진 놀이는 교사 확인 없이 확정한다(사용자 정책). 확인을 기다리던 것도 확정으로 바꾼다. 거부한 것은 그대로 둔다.
UPDATE follow_up SET status = 'confirmed' WHERE status = 'proposed';
-- 2) 요일별 특별활동 표(term.special)는 더 쓰지 않는다. 특별활동은 날짜별 일지의 머리표에서 읽는다.
--    알림장이 쓰는 정기 활동 목록(activities)은 그대로 둔다.
ALTER TABLE term DROP COLUMN special;
