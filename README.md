# 첫출근 개발용

개발 기준은 8792에서 실행 중인 앱 `877ccf6c1174`, 로컬 AI `1.5-5ae0c599`입니다. 2026-12-30 09:09:34에 시작된 8792 수신 프로세스의 PID `28400`이 앱의 PID 기록과 일치했습니다. 같은 시작 로그의 09:09:55 지문과 현행 실행본에서 다시 계산한 앱 지문도 일치해, 기존 인수본 `6b2d770bb43b`에서 현행 판으로 갱신했습니다.

## Windows에서 처음 설치하고 실행

1. Windows x64용 Python 3.14와 PostgreSQL 17.12 바이너리를 준비합니다. PostgreSQL 배포본의 `bin`, `lib`, `share`를 이 폴더의 `.runtime\pgsql` 아래에 배치합니다. 예를 들어 `.runtime\pgsql\bin\initdb.exe`가 있어야 합니다. 앱이 새 개발 DB를 초기화하므로 기존 DB 서비스나 데이터 폴더를 연결할 필요가 없습니다.
2. 이 폴더의 PowerShell에서 아래 명령을 실행합니다. pip 설치에는 패키지 저장소 또는 같은 버전의 오프라인 휠이 필요합니다. 앱은 기본적으로 이 PC의 `127.0.0.1:18882`, PostgreSQL은 `127.0.0.1:56483`을 씁니다. 포트가 이미 사용 중이면 초기화 전에 `config.example.toml`을 `config.toml`로 복사하고 두 값을 바꿉니다. 기본값이면 복사가 필요 없습니다.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1 init
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1 virtual-accounts
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1 start
```

3. 브라우저에서 `http://127.0.0.1:18882`를 엽니다. 계정 생성 명령은 가상 직원·작성자·검수자·운영자 총 6개를 만들고, 새 비밀번호를 `.runtime\main\virtual-accounts.txt`에 기록합니다. 파일에서 원하는 역할의 아이디와 암호를 확인해 로그인합니다. 앱을 끈 뒤 다시 켤 때는 `start`만 실행합니다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1 smoke
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1 stop
```

`smoke`는 가상 직원과 작성자로 로그인해 첫 화면을 확인합니다. 실제 자료는 개발 DB에 올리지 말고 가상 예시를 이용하세요. 실행 뒤 생성되는 계정 파일, DB, 로그는 `.runtime`에 있습니다.

## 선택 설치

- **로컬 AI**: llama.cpp Windows x64 Vulkan 빌드 `b13368`의 실행 파일과 DLL을 `local_ai\runtime\b13368`에, `Qwen3-8B-Q4_K_M.gguf`를 `local_ai\downloads\model`에 둡니다. 출처와 SHA-256은 `local_ai/runtime_config.py`에 있습니다. 인터넷이 되는 설치용 PC에서는 `.\.venv\Scripts\python.exe -m local_ai.install`로 공식 파일을 받을 수 있습니다. 이 설치기는 비교용 4B 모델도 받으므로 8B만 쓸 때는 위 두 경로에 필요한 파일을 배치하면 됩니다. 모델 없이 실행할 때는 작성 화면에서 **AI 없이 올리기**를 사용합니다.
- **새 영상 렌더링**: BtbN FFmpeg Windows x64 LGPL 빌드 `n8.1.3-27`의 `ffmpeg.exe`를 `.runtime\tools\ffmpeg-n8.1.3-27`에 둡니다. 출처는 [실행 파일 출처](licenses/실행-파일-출처.md)에 있습니다. 기본 예시 영상은 이미 들어 있습니다.

## 고칠 곳

| 기능 | 파일 |
|---|---|
| 화면과 그림 | `app/templates/`, `app/static/`의 CSS·JS, `app/static/art/`의 WebP·SVG |
| 채팅(1:1, 단체방, 실시간 상담)과 쪽지 | `app/chat.py`, `app/messages.py` |
| 로고, 홈 배너, 로그인 그림 | `app/brand.py` (운영실 → 설정에서 바꿈) |
| 휴게실 영상 | `app/lounge.py` |
| 기계실 3D 화면 | `app/static/room/` |
| DB 형식 | `app/schema.sql`, 옛 DB를 올리는 절차는 `app/manage.py` |
| 직원·작성자 동선과 승인 | `app/server.py`, `app/content.py`, `app/cells.py`, `app/approval.sql` |
| 매뉴얼·로컬 AI | `app/extract.py`, `local_ai/`의 각 기능 모듈과 `roles.json` |
| 게임 형식과 가상 예시 | `episode_format/`, `app/sample_extra.json`, `app/sample/` |

개발 서버는 이 폴더의 소스를 직접 읽습니다. 고친 뒤 `stop`, `start`로 다시 시작하세요. 로컬 AI 단위시험과 가상 입력은 `local_ai/tests/`에 있습니다. 모델 없이 작은 단위시험 하나를 실행하려면 아래 명령을 사용합니다.

```powershell
.\.venv\Scripts\python.exe -B -m unittest local_ai.tests.test_engine.Organize.test_sentences_and_numbers_are_verbatim
```

## 테스트판의 한계

- AI가 만든 정리나 문항은 원문과 맞춰 검수해야 합니다. 작성자와 검수자 모두 잘못 판단할 수 있으며, 직원 화면의 ‘완료’는 안전 교육 이수 증빙이 아닙니다.
- 스캔 PDF와 `.hwp`는 읽을 수 없습니다. 여러 단 PDF와 복잡한 표는 줄 순서를, HWPX는 자동 번호를 원문에서 확인하세요.
- 직원 화면은 부서별 공개 범위를 적용합니다. 작성자와 검수자는 운영실에서 모든 부서의 매뉴얼과 초안을 볼 수 있습니다.
- 새 위치의 DB 초기화와 가상 직원·작성자 첫 화면은 이전 인수본 `6b2d770bb43b`에서 확인했습니다. 현행 판으로 갱신할 때에는 실행본과 소스 지문을 대조했습니다. 현행 판의 새 위치 기동, 실제 모델 생성, 새 영상 렌더링, 사내망, 전체 회귀시험은 이번 확인 범위에 포함되지 않았습니다.

외부 구성 요소와 글꼴 조건은 [라이선스 안내](licenses/README.md)에 있습니다.
