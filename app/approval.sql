-- 공개의 마지막 문. 직원에게 보이는 콘텐츠와 영상에는 승인한 사람이 있어야 한다.
-- 예외는 설치할 때 넣은 예시뿐이다. 그때의 판과 내용이 samples 에 남아 있고, 앱은 이 표를 읽기만 한다.
-- 예시를 고치거나 복사하거나 새 판으로 옮기면 여기 적힌 것과 달라져 예외가 아니다.
CREATE TABLE samples (
  course_id bigint PRIMARY KEY REFERENCES courses,
  version_id bigint NOT NULL REFERENCES manual_versions,
  content jsonb NOT NULL,
  clip text NOT NULL DEFAULT ''                 -- 예시 영상의 파일 이름
);
CREATE FUNCTION check_course_approval() RETURNS trigger LANGUAGE plpgsql SET search_path = academy, pg_catalog AS $$
BEGIN
  IF NEW.origin = 'sample' AND NEW.reviewed_by IS NULL
     AND EXISTS (SELECT 1 FROM samples s WHERE s.course_id = NEW.id AND s.version_id = NEW.version_id AND s.content = NEW.content) THEN
    RETURN NEW;
  END IF;
  IF NEW.reviewed_by IS NULL THEN
    RAISE EXCEPTION '승인한 사람이 없는 콘텐츠는 공개할 수 없습니다' USING ERRCODE = 'check_violation';
  END IF;
  IF EXISTS (SELECT 1 FROM videos d WHERE d.course_id = NEW.id AND d.state = 'published' AND d.approved_by IS NULL) THEN
    RAISE EXCEPTION '승인한 사람이 없는 영상이 붙어 있습니다' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER course_approval BEFORE INSERT OR UPDATE ON courses FOR EACH ROW WHEN (NEW.state = 'published') EXECUTE FUNCTION check_course_approval();
CREATE FUNCTION check_video_approval() RETURNS trigger LANGUAGE plpgsql SET search_path = academy, pg_catalog AS $$
BEGIN
  IF NEW.approved_by IS NULL AND NOT EXISTS (SELECT 1 FROM samples s JOIN courses c ON c.id = s.course_id
      WHERE s.course_id = NEW.course_id AND s.clip <> '' AND s.clip = NEW.file AND c.origin = 'sample' AND c.reviewed_by IS NULL
        AND c.version_id = s.version_id AND c.content = s.content) THEN
    RAISE EXCEPTION '승인한 사람이 없는 영상은 공개할 수 없습니다' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER video_approval BEFORE INSERT OR UPDATE ON videos FOR EACH ROW WHEN (NEW.state = 'published') EXECUTE FUNCTION check_video_approval();
