CREATE SCHEMA academy;
COMMENT ON SCHEMA academy IS '6';                    -- 저장 형식 번호. manage.migrate 가 본다
SET LOCAL search_path = academy, pg_catalog;

CREATE TABLE settings (key text PRIMARY KEY, value text NOT NULL);
INSERT INTO settings VALUES ('post_retention_days', '365');

CREATE TABLE users (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  login text NOT NULL UNIQUE CHECK (login ~ '^[a-z0-9][a-z0-9._-]{2,39}$'),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
  department text NOT NULL CHECK (length(department) BETWEEN 1 AND 40),
  role text NOT NULL CHECK (role IN ('employee','author','reviewer','admin')),
  password_hash text NOT NULL,
  must_change boolean NOT NULL DEFAULT false,
  character text CHECK (character IN ('rookie','minsu','park','lee','vet','stock')),
  board_notice_at timestamptz,
  retired_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE sessions (
  token_hash bytea PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES users,
  csrf text NOT NULL,
  expires_at timestamptz NOT NULL,
  seen_at timestamptz NOT NULL DEFAULT now()        -- 마지막으로 쓴 때. 쓰지 않고 두면 로그인이 끝난다
);
CREATE INDEX ON sessions (user_id);
CREATE TABLE login_failures (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  login text NOT NULL,
  address text NOT NULL DEFAULT '',
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON login_failures (login, at);
CREATE INDEX ON login_failures (address, at);

-- 매뉴얼. current_version 은 검수를 마치고 공개된 개정본, latest_version 은 등록된 최신 개정본.
CREATE TABLE manuals (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  title text NOT NULL CHECK (length(title) BETWEEN 2 AND 120),
  departments text[] NOT NULL DEFAULT '{}',
  latest_version int NOT NULL DEFAULT 1,
  current_version int,
  created_by bigint REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (current_version IS NULL OR current_version <= latest_version)
);
CREATE TABLE manual_versions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  manual_id bigint NOT NULL REFERENCES manuals,
  version int NOT NULL CHECK (version > 0),
  title text NOT NULL,                              -- 승인할 때 manuals.title 로 옮긴다
  change_note text NOT NULL DEFAULT '',
  departments text[] NOT NULL DEFAULT '{}',
  source_file text NOT NULL DEFAULT '',
  -- 정리 자료. 담당자가 확정해야 콘텐츠를 만들 수 있다.
  facts jsonb NOT NULL DEFAULT '[]',
  whens jsonb NOT NULL DEFAULT '{}',                -- 담당자가 언제의 일인지 정한 것과 빼기로 한 줄. whens.py
  facts_state text NOT NULL DEFAULT 'none' CHECK (facts_state IN ('none','running','draft','confirmed')),
  facts_no int NOT NULL DEFAULT 1,
  facts_progress text NOT NULL DEFAULT '',
  facts_problem text NOT NULL DEFAULT '',
  facts_confirmed_by bigint REFERENCES users,
  emergency text[],                            -- 담당자가 확정한 응급 절의 이름. 빈 목록은 없다고 확인한 것, NULL 은 아직 정하지 않은 것
  approved_by bigint REFERENCES users,
  content_sha256 text NOT NULL,
  created_by bigint REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  UNIQUE (manual_id, version)
);
CREATE TABLE sections (
  version_id bigint NOT NULL REFERENCES manual_versions,
  position int NOT NULL,
  key text NOT NULL,
  body text NOT NULL,
  pages jsonb NOT NULL DEFAULT '[]',
  level int,                                   -- 제목 줄의 # 개수. 이 값을 적기 전에 등록한 판은 비어 있다
  PRIMARY KEY (version_id, position),
  UNIQUE (version_id, key)
);

CREATE TABLE courses (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version_id bigint NOT NULL REFERENCES manual_versions,
  kind text NOT NULL CHECK (kind IN ('game','quiz','video')),
  -- held: 매뉴얼이 바뀌어 직원에게 공개를 멈춘 상태
  state text NOT NULL CHECK (state IN ('generating','draft','review','published','held','retired')),
  origin text NOT NULL CHECK (origin IN ('local_ai','manual','sample')),
  content jsonb NOT NULL,
  fields jsonb NOT NULL DEFAULT '{}',          -- 글 칸마다 누가 썼는지와 근거 문장
  replaces bigint REFERENCES courses,
  edit_no int NOT NULL DEFAULT 1,
  progress text NOT NULL DEFAULT '',
  problem text NOT NULL DEFAULT '',
  created_by bigint REFERENCES users,
  submitted_by bigint REFERENCES users,
  reviewed_by bigint REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  -- 설치 예시를 뺀 모든 공개본은 작성·제출한 사람이 아닌 검수자의 승인이 있어야 한다. 예시의 범위는 approval.sql 이 더 좁힌다.
  CHECK (state <> 'published' OR origin = 'sample' OR (reviewed_by IS NOT NULL
         AND reviewed_by IS DISTINCT FROM created_by AND reviewed_by IS DISTINCT FROM submitted_by))
);
CREATE INDEX ON courses (version_id);
CREATE TABLE course_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  course_id bigint NOT NULL REFERENCES courses,
  actor_id bigint REFERENCES users,
  action text NOT NULL,
  note text NOT NULL DEFAULT '',
  content_sha256 text NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE photos (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  manual_id bigint NOT NULL REFERENCES manuals,
  name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('장소','설비','부품','도구','보호구','바른 예','틀린 예')),
  state text NOT NULL DEFAULT 'new' CHECK (state IN ('new','ok','removed')),   -- ok: 담당자가 이름과 종류를 확인함
  origin text NOT NULL DEFAULT 'upload' CHECK (origin IN ('upload','manual')),
  page int,
  uploaded_by bigint NOT NULL REFERENCES users,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE videos (
  course_id bigint PRIMARY KEY REFERENCES courses,
  state text NOT NULL CHECK (state IN ('rendering','review','published','failed')),
  file text NOT NULL DEFAULT '',
  seconds real NOT NULL DEFAULT 0,
  content_sha256 text NOT NULL,
  problem text NOT NULL DEFAULT '',
  requested_by bigint REFERENCES users,             -- 둘 다 비어 있는 것은 설치 예시뿐이다(approval.sql 이 막는다)
  approved_by bigint REFERENCES users,
  CONSTRAINT videos_check CHECK (state <> 'published' OR num_nulls(requested_by, approved_by) = 2 OR (approved_by IS NOT NULL AND requested_by IS NOT NULL AND approved_by <> requested_by))
);

CREATE TABLE progress (
  user_id bigint NOT NULL REFERENCES users,
  course_id bigint NOT NULL REFERENCES courses,
  state jsonb NOT NULL DEFAULT '{}',
  cleared_rounds int NOT NULL DEFAULT 0,
  completed_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, course_id)
);
CREATE TABLE decisions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES users,
  course_id bigint NOT NULL REFERENCES courses,
  kind text NOT NULL CHECK (kind IN ('round','quiz')),
  item int NOT NULL,
  choice text NOT NULL,
  correct boolean NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON decisions (user_id, course_id);
CREATE TABLE letter_reads (
  user_id bigint NOT NULL REFERENCES users,
  version_id bigint NOT NULL REFERENCES manual_versions,
  at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, version_id)
);

-- audience: 지금은 전 직원 공개('all')만 있다. 멘토 전용 질문이 정해지면 값과 조회 조건(community.VISIBLE)을 더한다.
CREATE TABLE posts (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  parent_id bigint REFERENCES posts ON DELETE CASCADE,
  author_id bigint NOT NULL REFERENCES users,
  audience text NOT NULL DEFAULT 'all' CHECK (audience IN ('all')),
  manual_id bigint REFERENCES manuals,
  departments text[] NOT NULL,                -- 글을 쓸 때 볼 수 있던 부서. 비어 있으면 전 직원. 나중에 매뉴얼의 부서를 넓혀도 이 글은 넓어지지 않는다
  context text NOT NULL DEFAULT '',
  title text NOT NULL DEFAULT '',
  body text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  hidden_at timestamptz,
  deleted_at timestamptz,
  seen_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((parent_id IS NULL) = (title <> ''))
);
CREATE INDEX ON posts (parent_id, created_at);
CREATE TABLE reports (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  post_id bigint NOT NULL REFERENCES posts ON DELETE CASCADE,
  reporter_id bigint NOT NULL REFERENCES users,
  reason text NOT NULL,
  at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  UNIQUE (post_id, reporter_id)
);
CREATE TABLE admin_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_id bigint REFERENCES users,
  action text NOT NULL,
  target text NOT NULL,
  note text NOT NULL DEFAULT '',
  at timestamptz NOT NULL DEFAULT now()
);
