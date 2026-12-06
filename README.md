# jobfit-api

채용공고 원문을 넣으면 LLM이 회사명, 직무, 경력 범위, 근무지, 필수·우대 기술, 3줄 요약을 JSON으로 추출해 저장하는 API입니다. 구직자 프로필을 등록하면 공고와의 매칭 점수를 SQL로 계산해 순위대로 보여 줍니다.

LLM 결과를 그대로 믿지 않습니다. 원문과 대조해 검증하고, 문제가 하나라도 있으면 `needs_review` 상태로 저장합니다. 사람이 확인한 뒤 승인해야 매칭 대상이 됩니다.

## 목차

- [기술 스택](#기술-스택)
- [DB 설계 (ERD)](#db-설계-erd)
- [API 목록](#api-목록)
- [주요 API 예시](#주요-api-예시)
- [AI 결과 검증 방식](#ai-결과-검증-방식)
- [오류 응답과 로그](#오류-응답과-로그)
- [실행 방법](#실행-방법)
- [테스트](#테스트)
- [AI 코딩 도구 활용 방식](#ai-코딩-도구-활용-방식)
- [폴더 구조](#폴더-구조)

## 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 언어 | Python 3.11 이상 (3.12에서 확인) |
| 웹 프레임워크 | FastAPI |
| DB | PostgreSQL, SQLAlchemy 2.0, Alembic |
| 검증 | Pydantic v2, pydantic-settings |
| LLM | Anthropic Claude API (기본 `claude-haiku-5-5`), API 키 없이 쓰는 규칙 기반 mock |
| 테스트 | pytest, FastAPI TestClient |

서버 코드는 Router / Service / Repository 3계층으로 나눴습니다.

- **Router**: HTTP 요청을 받아 Service에 넘깁니다. 예외는 잡지 않습니다.
- **Service**: 추출 흐름, 검증 규칙, 점수 해석 같은 업무 로직을 맡습니다. SQLAlchemy 예외를 직접 다루지 않습니다.
- **Repository**: DB 조회·저장과 SQL을 맡습니다.

## DB 설계 (ERD)

표 8개를 제3정규형(3NF)으로 설계했습니다. 표별 명세, 정규화 근거, 제약·인덱스는 [docs/ERD.md](docs/ERD.md)에 있습니다.

```mermaid
erDiagram
    companies ||--o{ job_postings : "게시"
    job_postings ||--o{ job_posting_skills : "요구"
    skills ||--o{ job_posting_skills : "사용됨"
    candidate_profiles ||--o{ profile_skills : "보유"
    skills ||--o{ profile_skills : "사용됨"
    job_postings ||--o{ llm_extractions : "추출 기록"
    llm_extractions ||--o{ extraction_issues : "검증 문제"

    companies {
        BIGINT company_id PK
        VARCHAR name UK "NOT NULL"
        TIMESTAMPTZ created_at "NOT NULL"
    }

    job_postings {
        BIGINT posting_id PK
        BIGINT company_id FK "NOT NULL"
        VARCHAR title "NOT NULL"
        VARCHAR source_hash UK "NOT NULL, 원문 SHA-256"
        TEXT raw_text "NOT NULL"
        VARCHAR location "NULL, 원문에 없으면 NULL"
        TEXT summary "NOT NULL, 정확히 3줄"
        SMALLINT min_experience_years "NOT NULL, >= 0"
        SMALLINT max_experience_years "NULL, >= min"
        VARCHAR status "NOT NULL, needs_review|approved"
        TIMESTAMPTZ created_at "NOT NULL"
        TIMESTAMPTZ updated_at "NOT NULL"
    }

    skills {
        BIGINT skill_id PK
        VARCHAR name UK "NOT NULL, 정규화된 이름"
    }

    job_posting_skills {
        BIGINT posting_id PK, FK
        BIGINT skill_id PK, FK
        VARCHAR requirement_type "NOT NULL, required|preferred"
    }

    candidate_profiles {
        BIGINT profile_id PK
        VARCHAR display_name "NOT NULL"
        SMALLINT experience_years "NOT NULL, >= 0"
        TIMESTAMPTZ created_at "NOT NULL"
    }

    profile_skills {
        BIGINT profile_id PK, FK
        BIGINT skill_id PK, FK
    }

    llm_extractions {
        BIGINT extraction_id PK
        BIGINT posting_id FK "NOT NULL"
        INT attempt_no "NOT NULL, >= 1"
        VARCHAR model_name "NOT NULL"
        VARCHAR prompt_version "NOT NULL"
        TEXT raw_response "NOT NULL"
        INT input_tokens "NOT NULL, >= 0"
        INT output_tokens "NOT NULL, >= 0"
        TIMESTAMPTZ created_at "NOT NULL"
    }

    extraction_issues {
        BIGINT id PK
        BIGINT extraction_id FK "NOT NULL, CASCADE"
        extraction_issue_type issue_type "NOT NULL, ENUM"
        VARCHAR field_name "NOT NULL"
        VARCHAR detail "NOT NULL"
    }
```

설계에서 내린 주요 판단입니다.

- **공고와 기술은 N:M입니다.** `job_posting_skills`로 나누고, 필수인지 우대인지는 연결 표의 `requirement_type`에 둡니다. 기술 이름은 `skills`에 한 번만 저장합니다. ([정규화 근거](docs/ERD.md#24-job_posting_skills-공고기술-연결))
- **검증 문제는 JSONB가 아니라 별도 표 `extraction_issues`에 둡니다.** 문제 종류는 ENUM이고, 종류별 집계와 인덱스 조회가 됩니다. ([2.8절](docs/ERD.md#28-extraction_issues-추출-검증-문제))
- **회사 이름은 UNIQUE입니다.** 사업자등록번호를 받을 수 없어 이름으로 구분합니다. 이 방식의 한계와 개선 방향은 [2.1절](docs/ERD.md#21-companies-회사)에 적었습니다.
- **경력 범위는 CHECK 제약으로 막습니다.** `min >= 0`, `max >= min`입니다.
- **인덱스는 자주 조회하는 열에 둡니다.** `status`와 연결 표의 `skill_id`, `extraction_id`에 걸었습니다.
- **같은 원문은 한 번만 저장합니다.** 원문의 SHA-256 해시를 `source_hash`(UNIQUE)에 넣습니다.

코드 리뷰를 받은 뒤 `0002` 마이그레이션으로 고친 것이 있습니다. 열 이름을 실제 값에 맞게 정리하고, 쓰지 않는 열 세 개를 지우고, `summary`를 NOT NULL로 바꿨습니다. 무엇을 왜 바꿨는지는 [ERD 변경 이력](docs/ERD.md#5-변경-이력)에 있습니다.

매칭·통계 SQL과 그 설명은 [docs/QUERIES.md](docs/QUERIES.md)에 있습니다.

## API 목록

| API | 설명 |
|---|---|
| `GET /health` | 서버와 DB 연결 상태 |
| `POST /postings/extract` | 공고 원문 `{"text": "..."}`에서 LLM으로 정보를 추출해 저장 |
| `GET /postings` | 공고 목록 (`?status=needs_review`, `limit`, `offset`) |
| `GET /postings/{id}` | 공고 상세 (기술, 요약, 최근 추출 기록과 검증 문제) |
| `PATCH /postings/{id}/approve` | 검토가 끝난 공고를 approved로 변경 |
| `POST /profiles` | 구직자 프로필 등록 `{"name", "career_years", "skills": []}` |
| `GET /profiles/{id}` | 프로필 조회 |
| `GET /profiles/{id}/matches?limit=10` | approved 공고와의 매칭 점수(100점 만점) 순위 |
| `GET /stats/skills?limit=10` | approved 공고에서 많이 요구하는 기술 순위 |

서버를 띄우면 http://localhost:8000/docs (Swagger UI)에서 모든 API를 직접 호출해 볼 수 있습니다.

## 주요 API 예시

아래 응답은 `LLM_PROVIDER=mock`으로 [samples/posting_1_backend.txt](samples/posting_1_backend.txt)를 넣었을 때의 결과입니다. id와 시각은 실행할 때마다 다릅니다.

### 1. 공고 추출 `POST /postings/extract`

요청

```json
{
  "text": "회사명: 샘플소프트\n포지션: 백엔드 개발자\n근무지: 서울 강남구\n경력: 3~7년\n...\n[자격요건]\n- Python으로 서비스를 개발한 경력 3년 이상\n- FastAPI 또는 Django로 REST API를 만들어 본 경험\n- PostgreSQL 테이블 설계와 쿼리 튜닝 경험\n\n[우대사항]\n- Docker 기반 배포 경험\n- AWS 운영 경험\n- Redis 캐시 사용 경험\n..."
}
```

응답 `201 Created`

```json
{
  "id": 1,
  "company_name": "샘플소프트",
  "title": "백엔드 개발자",
  "location": "서울 강남구",
  "career_min_years": 3,
  "career_max_years": 7,
  "status": "approved",
  "created_at": "2026-12-06T10:00:00Z",
  "updated_at": "2026-12-06T10:00:00Z",
  "required_skills": ["django", "fastapi", "postgresql", "python"],
  "preferred_skills": ["aws", "docker", "redis"],
  "summary": [
    "샘플소프트에서 백엔드 개발자 포지션을 채용합니다.",
    "경력 3~7년, 근무지는 서울 강남구입니다.",
    "필수 기술은 python, fastapi, django, postgresql, 우대 기술은 docker, aws, redis입니다."
  ],
  "raw_text": "(요청한 원문)",
  "latest_extraction": {
    "extraction_id": 1,
    "attempt_no": 1,
    "model_name": "mock-rule-based",
    "prompt_version": "mock-rule-v1",
    "input_tokens": 0,
    "output_tokens": 0,
    "raw_response": "{\"company_name\": \"샘플소프트\", ...}",
    "created_at": "2026-12-06T10:00:00Z",
    "issues": []
  }
}
```

검증에 걸린 공고는 `status`가 `needs_review`이고, `issues`에 문제가 담깁니다.

```json
"status": "needs_review",
"issues": [
  { "issue_type": "hallucinated_skill", "field_name": "required_skills", "detail": "원문에 'Kubernetes' 없음" }
]
```

### 2. 프로필 등록 `POST /profiles`

요청

```json
{ "name": "테스트 구직자", "career_years": 4, "skills": ["Python", "fastapi", "도커", "SQL"] }
```

응답 `201 Created`. 기술 이름은 공고와 같은 규칙으로 표준화됩니다(`도커` → `docker`).

```json
{ "id": 1, "name": "테스트 구직자", "career_years": 4, "skills": ["docker", "fastapi", "python", "sql"], "created_at": "2026-12-06T10:00:00Z" }
```

### 3. 매칭 `GET /profiles/1/matches?limit=10`

점수는 **필수 기술 일치 비율 × 70 + 우대 기술 일치 비율 × 20 + 경력이 범위 안이면 10**입니다. approved 공고만 대상으로, SQL 한 번(JOIN + GROUP BY)으로 계산합니다.

공고에 필수 기술이 하나도 없으면 필수 점수는 0점입니다. 비교할 근거가 없는 공고가 70점을 받아 순위 위로 올라가지 않게 하기 위해서입니다. 우대 기술이 없으면 우대 점수는 20점 만점입니다. 이유는 [docs/QUERIES.md](docs/QUERIES.md#필수-기술이-0개인-공고는-필수-점수-0점)에 적었습니다.

```json
{
  "profile_id": 1,
  "matches": [
    {
      "posting_id": 1,
      "company_name": "샘플소프트",
      "title": "백엔드 개발자",
      "location": "서울 강남구",
      "career_min_years": 3,
      "career_max_years": 7,
      "score": 51.7,
      "score_detail": { "required": 35.0, "preferred": 6.7, "career": 10.0 },
      "required_matched": 2,
      "required_total": 4,
      "preferred_matched": 1,
      "preferred_total": 3,
      "matched_skills": ["docker", "fastapi", "python"],
      "missing_required_skills": ["django", "postgresql"]
    }
  ]
}
```

계산은 다음과 같습니다.

| 항목 | 계산 | 점수 |
|---|---|---|
| 필수 기술 | 4개 중 2개 일치 (fastapi, python) → 2/4 × 70 | 35 |
| 우대 기술 | 3개 중 1개 일치 (docker) → 1/3 × 20 | 6.7 |
| 경력 | 4년이 3~7년 범위 안 | 10 |
| 합계 | | 51.7 |

### 4. 기술 수요 순위 `GET /stats/skills?limit=3`

```json
[
  { "skill": "python", "posting_count": 2, "required_count": 2, "preferred_count": 0 },
  { "skill": "aws", "posting_count": 2, "required_count": 0, "preferred_count": 2 },
  { "skill": "django", "posting_count": 1, "required_count": 1, "preferred_count": 0 }
]
```

샘플 1·2번이 approved일 때의 결과입니다. 정렬 기준은 공고 수, 필수 건수, 이름 순입니다.

## AI 결과 검증 방식

LLM 응답은 두 단계로 확인합니다.

1. **형식 검증 (Pydantic).** JSON인지, 필드 이름·타입이 맞는지 확인합니다. 요약이 정확히 3줄인지, `경력 최대 >= 최소`인지도 봅니다. 틀리면 LLM을 **1번만** 다시 부릅니다. 두 번 다 틀리면 502를 돌려주고 아무것도 저장하지 않습니다.
2. **내용 검증 (원문 대조).** 형식이 맞아도 내용이 틀릴 수 있으므로 원문과 대조합니다. 규칙은 [app/services/extraction_validation.py](app/services/extraction_validation.py)에 있습니다.

### 환각 확인 규칙 4가지

| # | issue_type | 확인 내용 | 예 |
|---|---|---|---|
| 1 | `hallucinated_skill` | 추출한 기술이 원문에 실제로 나오는가. 대소문자 차이와 별칭(`파이썬` = `Python`, `k8s` = `Kubernetes`)은 같은 것으로 봅니다. 영문은 단어 경계를 봐서 `java`가 `javascript` 안에서 걸리지 않습니다 | 원문에 없는 Kubernetes를 필수 기술로 추출 |
| 2 | `career_not_in_source` | 추출한 경력 숫자가 원문에 있는가. `3년`, `3~5년`, `3 years` 같은 표기에서 숫자를 모아 비교합니다. 최소 경력 0은 `신입`이나 숫자가 없어도 통과합니다 | 원문은 "3년 이상"인데 5년으로 추출 |
| 3 | `missing_required_field` | 회사명과 직무명이 비어 있지 않은가 | 회사명이 없는 공고 |
| 4 | `duplicate_skill_type` | 같은 기술이 필수와 우대에 동시에 들어가지 않았는가 | Docker가 양쪽에 있음 (필수로 저장) |

### needs_review 흐름

```mermaid
flowchart TD
    A[POST /postings/extract] --> B{같은 원문이 이미 있나}
    B -- 있음 --> X1[409 conflict]
    B -- 없음 --> C[LLM 호출]
    C --> D{형식 검증}
    D -- 실패 --> E{재시도했나}
    E -- 아니오 --> C
    E -- 예 --> X2[502 llm_failed, 저장 안 함]
    D -- 통과 --> F[원문 대조 규칙 4가지]
    F -- 문제 0건 --> G[approved로 저장]
    F -- 문제 1건 이상 --> H[needs_review로 저장<br/>extraction_issues에 문제 기록]
    H --> I[사람이 GET /postings?status=needs_review로 확인]
    I --> J[PATCH /postings/id/approve]
    J --> G
    G --> K[매칭과 기술 순위 계산에 포함]
```

- **needs_review 공고는 제외됩니다.** 매칭(`/profiles/{id}/matches`)과 기술 순위(`/stats/skills`) 모두 approved 공고만 계산합니다. 검증되지 않은 AI 결과가 점수에 섞이지 않습니다.
- **추출 기록은 모두 남깁니다.** LLM 원본 응답, 모델명, 프롬프트 버전, 토큰 수(재시도 포함 합계)는 `llm_extractions`에, 검증 문제는 `extraction_issues`에 저장합니다. 나중에 프롬프트를 바꿨을 때 문제 종류별 빈도를 비교할 수 있습니다.
- **기술 이름은 표준화해 저장합니다.** 소문자 표준 이름([app/skill_catalog.py](app/skill_catalog.py))으로 바꾸고, 이미 있는 기술은 재사용합니다.
- **같은 원문은 다시 추출하지 않습니다.** 원문의 SHA-256 해시로 중복을 막아 LLM 비용을 쓰지 않습니다.

## 오류 응답과 로그

### 오류 응답

모든 오류는 같은 형식으로 응답합니다([app/errors.py](app/errors.py)).

```json
{ "error": { "code": "not_found", "message": "공고 999번이 없습니다" } }
```

| 상태 | code | 경우 |
|---|---|---|
| 404 | `not_found` | 없는 공고·프로필 id, 없는 경로 |
| 409 | `conflict` | 같은 원문의 공고를 다시 추출 |
| 422 | `validation_error` | 입력 오류. message에는 필드와 이유만 담고 입력 값은 담지 않습니다 |
| 502 | `llm_failed` | LLM 실패: 시간 초과(30초), 형식 오류(1번 재시도 후), 인증·API 오류, 거절 |
| 500 | `internal_error` | 그 밖의 서버 오류. 자세한 내용은 서버 로그에만 남깁니다 |

예상하지 못한 예외도 500 응답으로 바뀌므로 서버는 멈추지 않습니다.

### 로그

INFO 수준으로 표준 출력에 남깁니다.

```text
2026-12-06 10:00:00,000 INFO [app.request] POST /postings/extract 201 812.4ms
2026-12-06 10:00:00,000 INFO [app.llm.base] LLM 호출 model=claude-haiku-5-5 call=1 input_tokens=1530 output_tokens=412 elapsed_ms=790.2 text_chars=1203
```

| 로그 | 남기는 것 | 남기지 않는 것 |
|---|---|---|
| 요청 로그 | 메서드, 경로, 상태 코드, 처리 시간 | 쿼리 문자열, 요청·응답 본문 |
| LLM 로그 | 모델명, 호출 순번, 입출력 토큰 수, 걸린 시간, 원문 글자 수 (실패하면 WARNING으로 오류 종류) | 공고 원문, API 키 |
| SQL 오류 | 오류 메시지 | 바인드 값. 엔진에 `hide_parameters=True`를 설정해 공고 원문이 찍히지 않게 했습니다 |
| httpx·anthropic 라이브러리 | WARNING 이상 | DEBUG 로그(요청 헤더가 찍힐 수 있음) |

## 실행 방법

Windows PowerShell 기준입니다.

### 1. 가상환경과 패키지

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`Activate.ps1` 실행이 막히면 먼저 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`를 실행하세요.

### 2. PostgreSQL 준비 (A 또는 B)

**A. PC에 설치된 PostgreSQL을 쓸 때**

`postgres` 관리자 계정으로 전용 계정과 DB를 만듭니다.

```powershell
psql -U postgres -c "CREATE USER jobfit WITH PASSWORD '원하는비밀번호';"
psql -U postgres -c "CREATE DATABASE jobfit OWNER jobfit;"
```

`psql`을 찾을 수 없다고 나오면 실행 파일 경로를 직접 지정하세요. 예: `& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres ...`

**B. Docker로 띄울 때**

```powershell
docker compose up -d
```

PC에 설치된 PostgreSQL(5432)과 겹치지 않도록 호스트 포트 5433으로 열립니다. 계정, 비밀번호, DB 이름은 모두 `jobfit`입니다(개발용).

### 3. 환경 변수 파일

```powershell
Copy-Item .env.example .env
```

`.env`의 `DATABASE_URL`을 2단계에서 고른 방법에 맞게 고칩니다. `.env`는 `.gitignore`에 들어 있어 커밋되지 않습니다.

| 방법 | DATABASE_URL |
|---|---|
| A. 설치된 PostgreSQL | `postgresql+psycopg://jobfit:<비밀번호>@localhost:5432/jobfit` |
| B. Docker | `postgresql+psycopg://jobfit:jobfit@localhost:5433/jobfit` |

비밀번호에 `@`, `:`, `/`, `%` 같은 문자가 있으면 URL 인코딩해서 넣으세요(예: `@` → `%40`).

LLM은 `LLM_PROVIDER`로 고릅니다.

| 값 | 동작 |
|---|---|
| `mock` (기본) | API 키 없이 규칙 기반으로 추출합니다. `회사명:`, `포지션:`, `근무지:`, `경력:` 줄과 `[자격요건]`, `[우대사항]` 구역을 읽습니다. 테스트와 데모용입니다 |
| `anthropic` | Claude API를 호출합니다. 모델은 `ANTHROPIC_MODEL`(기본 `claude-haiku-5-5`)이고, 응답은 JSON 스키마로 강제합니다. 호출 한 번의 제한 시간은 `LLM_TIMEOUT_SECONDS`(기본 30초)입니다. 정해진 항목을 뽑는 단순 추출이라 빠르고 저렴한 Haiku를 기본으로 씁니다. 서버 측 fallback은 쓰지 않습니다. 모델이 요청을 거절하면(`refusal`) 502로 응답합니다 |

`anthropic`을 쓰려면 인증이 필요합니다. 터미널에서 `ant auth login`으로 Claude Console 계정에 로그인하거나(키 없이 동작), `.env`에 `ANTHROPIC_API_KEY`를 넣으세요.

### 4. 마이그레이션

```powershell
alembic upgrade head
alembic check
```

마이그레이션은 두 개입니다.
- `0001_initial`: 표 8개와 ENUM 타입 `extraction_issue_type`을 만듭니다.
- `0002_review_fixes`: 코드 리뷰를 반영합니다.

`alembic check`가 `No new upgrade operations detected.`를 출력하면 모델과 DB 스키마가 일치한다는 뜻입니다. 되돌리려면 `alembic downgrade base`를 실행합니다.

### 5. 서버 실행과 확인

```powershell
uvicorn app.main:app --reload
curl.exe http://localhost:8000/health
```

- DB 연결 정상: `200 {"status":"ok","database":"ok"}`
- DB 연결 실패: `503 {"status":"degraded","database":"unavailable"}`

### 6. 샘플 공고로 해 보기

[samples/](samples/)에 가상 공고 3개가 있습니다. 회사명은 모두 지어낸 것입니다.

| 파일 | mock 모드 결과 |
|---|---|
| `posting_1_backend.txt` | approved |
| `posting_2_data.txt` | approved (한글 별칭 `파이썬`, `쿠버네티스` 등을 표준 이름으로 저장) |
| `posting_3_needs_review.txt` | needs_review (회사명 없음, Docker가 필수·우대에 중복) |

```powershell
$text = Get-Content samples\posting_1_backend.txt -Raw -Encoding utf8
$body = [System.Text.Encoding]::UTF8.GetBytes((@{ text = $text } | ConvertTo-Json))
Invoke-RestMethod -Method Post -Uri http://localhost:8000/postings/extract -ContentType "application/json; charset=utf-8" -Body $body

Invoke-RestMethod "http://localhost:8000/postings?status=needs_review"
Invoke-RestMethod -Method Patch http://localhost:8000/postings/3/approve

$profileBody = [System.Text.Encoding]::UTF8.GetBytes((@{ name = "테스트 구직자"; career_years = 4; skills = @("Python", "FastAPI", "도커", "SQL") } | ConvertTo-Json))
$created = Invoke-RestMethod -Method Post -Uri http://localhost:8000/profiles -ContentType "application/json; charset=utf-8" -Body $profileBody
Invoke-RestMethod "http://localhost:8000/profiles/$($created.id)/matches?limit=10" | ConvertTo-Json -Depth 5
Invoke-RestMethod "http://localhost:8000/stats/skills?limit=10"
```

같은 파일을 두 번 보내면 409가 나옵니다. 처음부터 다시 하려면 `alembic downgrade base`, `alembic upgrade head`로 DB를 비우세요.

## 테스트

```powershell
pytest
```

테스트는 `.env` 설정과 관계없이 항상 mock LLM을 씁니다.

| 종류 | 확인하는 것 | 실행 조건 |
|---|---|---|
| 단위·API 테스트 (31개) | 기술 이름 정규화, 검증 규칙 4가지, LLM 응답 파싱과 1회 재시도, 샘플 3개 mock 추출, 오류 응답 형식(404·422·502), 요청·LLM 로그에 원문이 없는지, health | 항상 |
| DB 통합 테스트 (15개) | 정상 추출 → approved, 원문에 없는 기술 → needs_review, 중복 409, 매칭 점수(51.7 / 46.7 / 17.5), 필수 기술 0개 공고의 필수 점수 0점, 기술 순위, 없는 id → 404 | `TEST_DATABASE_URL`이 있을 때 |

PostgreSQL 18 테스트 DB를 지정해 실행한 결과는 `46 passed`입니다.

DB 통합 테스트는 운영 DB와 다른 빈 DB가 필요합니다. 테스트가 표를 만들고, 끝나면 지웁니다.

```powershell
psql -U postgres -c "CREATE DATABASE jobfit_test OWNER jobfit;"
$env:TEST_DATABASE_URL = "postgresql+psycopg://jobfit:<비밀번호>@localhost:5432/jobfit_test"
pytest -v
```

## AI 코딩 도구 활용 방식

이 프로젝트는 AI 코딩 도구(Claude Code)를 써서 만들었습니다. 역할은 이렇게 나눴습니다. **무엇을 만들지와 판단 기준은 제가 정하고, 구현은 AI에게 맡기고, 결과는 체크리스트와 테스트로 확인합니다.**

### 1. 설계는 직접 했습니다

AI에게 코드를 맡기기 전에 요구사항과 제약을 먼저 문서로 정했습니다.

- **규칙 (CLAUDE.md).** 프로젝트 루트의 [CLAUDE.md](CLAUDE.md)에 AI가 매번 따를 규칙을 적었습니다.
  - Router / Service / Repository 3계층
  - 비밀 값은 `.env`에만 두기
  - 요청하지 않은 기능은 만들지 않기
  - 단계마다 확인 방법을 알려 주기
- **DB 설계 먼저.** 첫 요청은 "코드는 만들지 말고 DB 설계만"이었습니다. ERD를 받아 검토한 뒤 두 가지를 직접 결정했습니다.
  - 검증 문제는 JSONB 대신 별도 표(`extraction_issues`)로 나눈다.
  - 회사 이름 UNIQUE는 유지하되, 한계와 개선 방향을 문서에 남긴다.
- **기준은 숫자로 정했습니다.**
  - 매칭 점수 공식: 70 / 20 / 10
  - LLM 제한 시간 30초, 형식 오류 재시도 1번
  - 환각 확인 규칙 4가지
  - 상태 코드: 404 / 422 / 502
  - 로그에 남기지 않을 것: API 키, 공고 원문
- **작게 나눠 요청했습니다.** 한 번에 하나씩 요청하고 단계마다 커밋했습니다.
  1. DB 설계
  2. 뼈대와 `/health`
  3. 추출·검증
  4. 매칭·통계
  5. 오류·로그·테스트
  6. 리뷰

### 2. 구현은 AI에게 맡겼습니다

각 단계 요청에는 입력, 출력, 제약을 구체적으로 적었습니다. 예를 들면 "응답은 JSON만, 30초 제한, 형식 오류면 1번만 재시도, 문제가 하나라도 있으면 needs_review"처럼 씁니다. AI가 판단해야 했던 세부 사항은 문서에 남기게 했습니다. 문서로 남겨 두니 리뷰할 수 있었습니다. 예를 들어 AI는 "필수 기술이 0개인 공고는 필수 점수 만점"으로 정했습니다. 코드 리뷰에서 이 규칙 때문에 순위가 왜곡된다는 지적을 받고 0점으로 바꿨습니다. 그 이유도 [docs/QUERIES.md](docs/QUERIES.md#필수-기술이-0개인-공고는-필수-점수-0점)에 남겼습니다.

### 3. 체크리스트와 테스트로 검증했습니다

AI가 만든 코드를 그대로 믿지 않고 두 가지로 확인했습니다.

**테스트.** 요구사항 하나에 테스트 하나 이상을 대응시켰습니다.

| 요구사항 | 테스트 |
|---|---|
| 정상 추출 → approved | `test_extract_clean_posting_is_approved` |
| 원문에 없는 기술 → needs_review | `test_skill_not_in_source_is_needs_review` (원문에 없는 기술을 끼워 넣는 가짜 LLM 사용) |
| 매칭 점수 계산 | `test_matches_are_scored_in_sql` (손으로 계산한 51.7점과 비교) |
| 없는 공고 → 404 | `test_missing_posting_returns_404_in_common_format` |
| 원문·API 키를 로그에 남기지 않기 | `test_llm_log_has_model_tokens_and_time_but_not_source_text` |

**리뷰 체크리스트.** 기능을 다 만든 뒤 네 가지 기준으로 전체 코드를 리뷰하게 했습니다. 다음 문제가 실제로 나와 고쳤습니다.

| 기준 | 발견한 문제 | 수정 |
|---|---|---|
| 비밀 값 노출 | SQL 오류가 나면 SQLAlchemy가 바인드 값을 예외 메시지에 넣어, 서버 오류 로그에 공고 원문 전체가 찍힐 수 있었음 | DB 엔진에 `hide_parameters=True` 설정 |
| 서버 안정성 | API 키·로그인 정보가 없으면 SDK가 `TypeError`를 던져 502가 아니라 500으로 응답 | LLM 오류로 바꿔 502로 응답, 테스트 추가 |
| 계층 구조 | Service가 SQLAlchemy 예외(`IntegrityError`, `SQLAlchemyError`)를 직접 처리 | DB 예외 처리를 Repository로 옮김 |
| 요청하지 않은 기능 | 요청은 "LLM 실패는 502"였는데 AI가 타임아웃을 504로 따로 나눔 | 502 하나로 합침 |
| 사용하지 않는 코드 | 테스트에서만 쓰는 필드(`llm_calls`) | 삭제 |

**사람의 코드 리뷰.** 그다음 사람에게 코드 리뷰를 받았습니다. 지적받은 여섯 가지는 다음과 같습니다.
- 열 이름이 실제 값과 맞지 않음(`source_url`에 해시가 들어감)
- `summary`가 NULL을 허용함
- 쓰지 않는 열 세 개
- FK 열 이름 불일치(`extraction_log_id`)
- 기본 모델 선택
- 필수 기술 0개인 공고의 점수 규칙

이미 적용된 `0001`은 건드리지 않고 `0002` 마이그레이션으로 고쳤습니다. 그리고 다음 세 가지로 확인했습니다.
- 데이터가 들어 있는 DB에서 `upgrade` → `downgrade` → `upgrade`를 돌려 봤습니다.
- `alembic check`를 돌렸습니다.
- 마이그레이션으로 만든 DB와 모델로 바로 만든 DB의 제약·인덱스를 비교했습니다.

이 확인 과정에서 원래 지적에 없던 버그 두 개가 더 나왔습니다.

| 발견한 문제 | 원인 | 수정 |
|---|---|---|
| `alembic` 명령이 실행되지 않음 | `alembic.ini`의 한글 주석을 OS 기본 인코딩(cp1252)으로 읽다가 실패 | `alembic.ini`를 영문(ASCII)으로만 작성 |
| CHECK 제약 9개의 이름이 `ck_job_postings_ck_job_postings_status_valid`처럼 두 번 붙음 | `0001`에서 완성된 이름을 넘겼는데 이름 규칙이 한 번 더 적용됨. `alembic check`는 CHECK 이름을 비교하지 않아 그동안 드러나지 않음 | `0002`에서 9개 이름을 모두 바로잡음 |

이 과정에서 배운 점이 있습니다. AI는 요청을 "더 낫게" 바꾸려는 경향이 있습니다(504 분리처럼). 또 정상 경로는 잘 만들지만, 실패 경로의 부작용은 놓치기 쉽습니다(오류 로그에 원문이 찍히는 문제처럼). 그래서 요구사항은 숫자와 금지 사항으로 구체적으로 적고, 실패 경로는 테스트로 직접 확인하는 것이 중요했습니다. 도구의 "통과"도 그 도구가 무엇을 비교하는지 알아야 믿을 수 있었습니다(CHECK 제약 이름처럼).

## 폴더 구조

```
app/
  main.py            FastAPI 앱 생성, 오류 핸들러·요청 로그·라우터 등록
  config.py          .env 설정 읽기
  db.py              엔진, 세션, Base(제약 이름 규칙)
  models.py          SQLAlchemy 모델 (docs/ERD.md)
  schemas.py         Pydantic 스키마 (LLM 응답 형식, API 요청·응답)
  errors.py          오류 종류와 {"error": {...}} 응답 핸들러
  logging_config.py  로그 설정과 요청 로그 미들웨어
  skill_catalog.py   기술 이름 표준화와 별칭 표
  routers/           HTTP 계층
  services/          업무 로직 계층 (추출 흐름, 검증 규칙, 매칭 결과 변환)
  repositories/      DB 접근 계층 (매칭·통계 SQL 포함)
  llm/               LLM 클라이언트 (mock / anthropic, 프롬프트, 형식 오류 1회 재시도, 호출 로그)
alembic/             마이그레이션
docs/                ERD.md (DB 설계), QUERIES.md (주요 SQL)
samples/             테스트용 가상 채용공고
tests/
```
