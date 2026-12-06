# jobfit-api

채용공고 원문에서 LLM으로 기술·경력·근무지·요약을 추출해 저장하고, 구직자 프로필과 매칭하는 API입니다.
DB 설계는 [docs/ERD.md](docs/ERD.md)에 있습니다.

현재 구현 범위: DB 스키마(모델 + 초기 마이그레이션), `GET /health`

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

### 테스트

```powershell
pytest
```

health 테스트는 가짜 저장소를 써서 DB 없이 돌아갑니다.

## 폴더 구조

```
app/
  main.py           FastAPI 앱 생성, 라우터 등록
  config.py         .env 설정 읽기
  db.py             엔진, 세션, Base(제약 이름 규칙)
  models.py         SQLAlchemy 모델 (docs/ERD.md)
  schemas.py        Pydantic 응답 스키마
  routers/          HTTP 계층
  services/         비즈니스 로직 계층
  repositories/     DB 접근 계층
  llm/              LLM 연동 (예정)
alembic/            마이그레이션
tests/
```
