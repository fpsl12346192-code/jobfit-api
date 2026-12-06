# jobfit-api

채용공고 원문에서 LLM으로 기술·경력·근무지·요약을 추출해 저장하고, 구직자 프로필과 매칭하는 API입니다.
DB 설계는 [docs/ERD.md](docs/ERD.md)에 있습니다.

현재 구현 범위

| API | 설명 |
|---|---|
| `GET /health` | 서버·DB 연결 상태 |
| `POST /postings/extract` | 공고 원문 `{"text": "..."}`에서 LLM으로 정보를 추출해 저장 |
| `GET /postings` | 공고 목록 (`?status=needs_review`, `limit`, `offset`) |
| `GET /postings/{id}` | 공고 상세 (기술, 요약, 최근 추출 기록과 검증 문제) |
| `PATCH /postings/{id}/approve` | 검토가 끝난 공고를 approved로 변경 |
| `POST /profiles` | 구직자 프로필 등록 `{"name", "career_years", "skills": []}` |
| `GET /profiles/{id}` | 프로필 조회 |
| `GET /profiles/{id}/matches?limit=10` | approved 공고와의 매칭 점수(100점 만점) 순위, 일치한 기술·부족한 필수 기술 포함 |
| `GET /stats/skills?limit=10` | approved 공고에서 많이 요구하는 기술 순위 |

매칭 점수는 필수 기술 일치 비율 × 70 + 우대 기술 일치 비율 × 20 + 경력 범위 안이면 10입니다. 매칭과 기술 순위는 SQL 한 번(JOIN + GROUP BY)으로 계산합니다. SQL과 설명은 [docs/QUERIES.md](docs/QUERIES.md)에 있습니다.

## 추출과 검증 흐름

1. 같은 원문이 이미 있으면 LLM을 부르지 않고 409를 돌려줍니다. 요청에 URL이 없어서 원문 SHA-256 해시를 `job_postings.source_url`에 넣어 중복을 막습니다.
2. LLM이 JSON으로 추출합니다. 응답이 JSON이 아니거나 형식(Pydantic `ExtractionResult`)에 맞지 않으면 **1번만** 다시 호출합니다. 두 번 다 틀리면 502, 30초 안에 답이 없으면 504를 돌려주고 아무것도 저장하지 않습니다.
3. 추출 결과를 원문과 대조합니다. 하나라도 걸리면 `needs_review`, 모두 통과하면 `approved`로 저장합니다.
   - 원문에 없는 기술(환각). 대소문자 차이와 별칭(`파이썬` = `Python`)은 같은 것으로 봅니다.
   - 원문에 없는 경력 숫자
   - 비어 있는 회사명·직무명
   - 필수와 우대에 동시에 들어간 기술
4. 기술 이름은 소문자 표준 이름(`app/skill_catalog.py`)으로 바꿔 저장하고, 이미 있으면 재사용합니다.
5. LLM 원본 응답, 모델명, 프롬프트 버전, 토큰 수(재시도한 호출까지 합산)는 `llm_extractions`에, 검증 문제는 `extraction_issues`에 남깁니다.

## LLM 설정

`.env`의 `LLM_PROVIDER`로 고릅니다.

| 값 | 동작 |
|---|---|
| `mock` (기본) | API 키 없이 규칙 기반으로 추출합니다. `회사명:`, `포지션:`, `근무지:`, `경력:` 줄과 `[자격요건]`, `[우대사항]` 구역을 읽습니다. 테스트와 데모용입니다. |
| `anthropic` | Claude API(`ANTHROPIC_MODEL`, 기본 `claude-opus-5-5`)를 호출합니다. 응답은 JSON 스키마로 강제하고, 호출 한 번의 제한 시간은 `LLM_TIMEOUT_SECONDS`(기본 30초)입니다. |

`anthropic`을 쓰려면 인증이 필요합니다. 터미널에서 `ant auth login`으로 Claude Console 계정에 로그인하거나(키 없이 동작), `.env`에 `ANTHROPIC_API_KEY`를 넣으세요.

`anthropic` 모드는 두 가지 설정을 켜 두었습니다([app/llm/anthropic_client.py](app/llm/anthropic_client.py)).

- `effort: "low"`: 추출은 단순 작업이라 낮은 사고 수준으로 응답 시간을 줄입니다.
- 서버 측 fallback(`fallbacks: "default"`, 베타): 안전 분류기가 요청을 거절하면 API가 같은 호출 안에서 다른 모델로 다시 처리합니다. 끄려면 `betas`와 `fallbacks` 인자를 지우면 됩니다.

## 오류 응답

모든 오류는 같은 형식으로 응답합니다([app/errors.py](app/errors.py)).

```json
{ "error": { "code": "not_found", "message": "공고 999번이 없습니다" } }
```

| 상태 | code | 경우 |
|---|---|---|
| 404 | `not_found` | 없는 공고·프로필 id, 없는 경로 |
| 409 | `conflict` | 같은 원문의 공고를 다시 추출 |
| 422 | `validation_error` | 입력 오류. message에는 필드와 이유만 담고 입력 값은 담지 않습니다 |
| 502 | `llm_failed` | LLM 응답 형식 오류(1번 재시도 후), 인증 실패, API 오류, 거절 |
| 504 | `llm_timeout` | LLM이 제한 시간(30초) 안에 답하지 않음 |
| 500 | `internal_error` | 그 밖의 서버 오류(자세한 내용은 서버 로그에만 남김) |

## 로그

INFO 수준으로 표준 출력에 남깁니다([app/logging_config.py](app/logging_config.py), [app/llm/base.py](app/llm/base.py)).

```text
2026-12-06 10:00:00,000 INFO [app.request] POST /postings/extract 201 812.4ms
2026-12-06 10:00:00,000 INFO [app.llm.base] LLM 호출 model=claude-opus-5-5 call=1 input_tokens=1530 output_tokens=412 elapsed_ms=790.2 text_chars=1203
```

- 요청 로그: 메서드, 경로, 상태 코드, 처리 시간. 쿼리 문자열과 본문은 남기지 않습니다.
- LLM 로그: 모델명, 몇 번째 호출인지, 입력·출력 토큰 수, 걸린 시간, 원문 글자 수. 공고 원문과 API 키는 남기지 않습니다. 실패하면 WARNING으로 오류 종류만 남깁니다.
- httpx·anthropic 라이브러리 로그는 요청 헤더가 찍힐 수 있어 WARNING 이상만 남깁니다.

## 준비물

- Python 3.11 이상
- PostgreSQL: 아래 두 방법 중 하나
  - **A. PC에 이미 설치된 PostgreSQL**
  - **B. Docker** (`docker-compose.yml`)

## 실행 방법 (Windows PowerShell 기준)

### 1. 가상환경과 패키지

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`Activate.ps1` 실행이 막히면 먼저 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`를 실행하세요.

### 2. PostgreSQL 준비 (A 또는 B)

#### A. PC에 설치된 PostgreSQL을 쓸 때

psql(또는 pgAdmin의 Query Tool)에서 `postgres` 관리자 계정으로 접속해 전용 계정과 DB를 만듭니다.

```powershell
psql -U postgres -c "CREATE USER jobfit WITH PASSWORD '원하는비밀번호';"
psql -U postgres -c "CREATE DATABASE jobfit OWNER jobfit;"
```

`psql`을 찾을 수 없다고 나오면 설치 폴더의 실행 파일을 직접 지정하세요. 예: `& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres ...`

#### B. Docker로 띄울 때

```powershell
docker compose up -d
```

PC에 설치된 PostgreSQL(5432)과 겹치지 않도록 **호스트 포트 5433**으로 열립니다. 계정/비밀번호/DB 이름은 모두 `jobfit`입니다(개발용).

### 3. 환경 변수 파일

```powershell
Copy-Item .env.example .env
```

`.env`의 `DATABASE_URL`을 2단계에서 고른 방법에 맞게 고칩니다.

| 방법 | DATABASE_URL |
|---|---|
| A. 설치된 PostgreSQL | `postgresql+psycopg://jobfit:<비밀번호>@localhost:5432/jobfit` |
| B. Docker | `postgresql+psycopg://jobfit:jobfit@localhost:5433/jobfit` |

비밀번호에 `@`, `:`, `/`, `%` 같은 문자가 있으면 URL 인코딩해서 넣어야 합니다(예: `@` → `%40`).

### 4. 마이그레이션

```powershell
alembic upgrade head
```

표 8개(companies, job_postings, skills, job_posting_skills, candidate_profiles, profile_skills, llm_extractions, extraction_issues)와 ENUM 타입 `extraction_issue_type`이 만들어집니다. 되돌리려면 `alembic downgrade base`를 실행합니다.

### 5. 서버 실행

```powershell
uvicorn app.main:app --reload
```

### 6. 확인

```powershell
curl.exe http://localhost:8000/health
```

- DB 연결 정상: `200 {"status":"ok","database":"ok"}`
- DB 연결 실패: `503 {"status":"degraded","database":"unavailable"}`

브라우저에서 http://localhost:8000/docs 를 열면 Swagger UI로도 볼 수 있습니다.

### 7. 샘플 공고로 추출해 보기

[samples/](samples/)에 테스트용 가상 공고 3개가 있습니다(회사명은 모두 지어낸 것).

| 파일 | mock 모드 결과 |
|---|---|
| `posting_1_backend.txt` | approved |
| `posting_2_data.txt` | approved (한글 별칭 `파이썬`, `쿠버네티스` 등을 표준 이름으로 저장) |
| `posting_3_needs_review.txt` | needs_review (회사명 없음, Docker가 필수·우대에 중복) |

Swagger UI(`/docs`)에서 `POST /postings/extract`에 원문을 붙여 넣거나, PowerShell에서 다음처럼 보냅니다.

```powershell
$text = Get-Content samples\posting_1_backend.txt -Raw -Encoding utf8
$body = [System.Text.Encoding]::UTF8.GetBytes((@{ text = $text } | ConvertTo-Json))
Invoke-RestMethod -Method Post -Uri http://localhost:8000/postings/extract -ContentType "application/json; charset=utf-8" -Body $body

Invoke-RestMethod "http://localhost:8000/postings?status=needs_review"
Invoke-RestMethod -Method Patch http://localhost:8000/postings/3/approve
```

프로필을 만들고 매칭 결과를 봅니다.

```powershell
$profileBody = [System.Text.Encoding]::UTF8.GetBytes((@{ name = "홍길동"; career_years = 4; skills = @("Python", "FastAPI", "도커", "SQL") } | ConvertTo-Json))
$created = Invoke-RestMethod -Method Post -Uri http://localhost:8000/profiles -ContentType "application/json; charset=utf-8" -Body $profileBody
Invoke-RestMethod "http://localhost:8000/profiles/$($created.id)/matches?limit=10" | ConvertTo-Json -Depth 5
Invoke-RestMethod "http://localhost:8000/stats/skills?limit=10"
```

같은 파일을 두 번 보내면 409가 나옵니다. 다시 해 보려면 DB를 비우세요(`alembic downgrade base`, `alembic upgrade head`).

### 테스트

```powershell
pytest
```

- DB 없이 도는 테스트: health, 기술 이름 정규화, 검증 규칙 4가지, LLM 응답 파싱과 1회 재시도, 샘플 3개의 mock 추출 결과, 오류 응답 형식(404·422·502·504), 요청 로그와 LLM 로그
- DB 통합 테스트([tests/test_postings_api.py](tests/test_postings_api.py), [tests/test_profiles_api.py](tests/test_profiles_api.py)): 매칭 점수와 기술 순위 SQL은 이 테스트로만 확인됩니다. `TEST_DATABASE_URL`이 있을 때만 돕니다. 운영 DB와 다른 빈 DB를 만들어 지정하세요. 테스트가 표를 만들고 끝나면 지웁니다.

```powershell
psql -U postgres -c "CREATE DATABASE jobfit_test OWNER jobfit;"
$env:TEST_DATABASE_URL = "postgresql+psycopg://jobfit:<비밀번호>@localhost:5432/jobfit_test"
pytest
```

테스트는 `.env`의 설정과 관계없이 항상 mock LLM을 씁니다.

## 폴더 구조

```
app/
  main.py           FastAPI 앱 생성, 라우터 등록
  config.py         .env 설정 읽기
  db.py             엔진, 세션, Base(제약 이름 규칙)
  models.py         SQLAlchemy 모델 (docs/ERD.md)
  schemas.py        Pydantic 스키마 (LLM 응답 형식, API 요청·응답)
  skill_catalog.py  기술 이름 표준화와 별칭 표
  routers/          HTTP 계층: 요청을 받아 Service에 넘기고, 예외를 HTTP 상태 코드로 바꾼다
  services/         비즈니스 로직 계층: 검증 규칙(extraction_validation.py), 추출·저장 흐름
  repositories/     DB 접근 계층
  llm/              LLM 클라이언트 (mock / anthropic, 프롬프트, 형식 오류 1회 재시도)
alembic/            마이그레이션
samples/            테스트용 가상 채용공고
tests/
```
