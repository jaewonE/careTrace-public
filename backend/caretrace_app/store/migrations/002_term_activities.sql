-- 판 2: 텀의 정기 활동 목록. [{"name", "desc", "kind": "special"|"regular"}]
-- core의 반 정보 글(특별활동·그 밖의 정기 활동)을 같게 만들려는 것이다. special(요일별 특별활동)은 그대로 둔다.
ALTER TABLE term ADD COLUMN activities TEXT NOT NULL DEFAULT '[]';
