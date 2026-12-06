# ERD: 채용공고 기술 추출 · 구직자 매칭

> 대상 DBMS: PostgreSQL 기준(`TEXT`, `TIMESTAMPTZ`, `ENUM` 타입). 다른 DBMS에서는 타입 이름만 바꾸면 됩니다.
> 이 문서는 설계만 다룹니다. DDL과 마이그레이션 코드는 포함하지 않습니다.
> 마이그레이션: `0001_initial`(처음 설계) → `0002_review_fixes`(코드 리뷰 반영, [5장](#5-변경-이력)).

## 1. 전체 구조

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

관계 요약

| 부모 | 자식 | 카디널리티 | 삭제 규칙 |
|---|---|---|---|
| companies | job_postings | 1 : N | RESTRICT (공고가 남아 있는 회사는 삭제하지 않음) |
| job_postings | job_posting_skills | 1 : N | CASCADE |
| skills | job_posting_skills | 1 : N | RESTRICT |
| candidate_profiles | profile_skills | 1 : N | CASCADE |
| skills | profile_skills | 1 : N | RESTRICT |
| job_postings | llm_extractions | 1 : N | CASCADE |
| llm_extractions | extraction_issues | 1 : N | CASCADE |

`job_postings`와 `candidate_profiles`는 `skills`를 사이에 둔 N:M 관계입니다. 이 관계를 연결표 두 개로 풀었습니다.

---

## 2. 표별 명세와 정규화 근거

표기: **PK** 기본키, **FK** 외래키, **UQ** UNIQUE, **NN** NOT NULL, **CK** CHECK, **IX** 인덱스

### 2.1 `companies` (회사)

| 열 | 타입 | 제약 |
|---|---|---|
| company_id | BIGINT | PK (자동 증가) |
| name | VARCHAR(200) | NN, UQ |
| created_at | TIMESTAMPTZ | NN, 기본값 now() |

**왜 분리했나**
- 회사 정보를 공고 표에 두면 `posting_id → company_id → name` 같은 **이행 종속**이 생깁니다. 3NF 위반입니다.
- 공고 표에 두면 같은 회사의 공고 수만큼 회사 이름이 반복됩니다. 그러면 이름을 바꿀 때 행마다 고쳐야 하고(갱신 이상), 공고가 하나도 없으면 회사를 등록할 수 없으며(삽입 이상), 마지막 공고를 지우면 회사 정보도 함께 사라집니다(삭제 이상).
- 단일 PK이고 모든 열이 `company_id`에만 종속하므로 2NF와 3NF를 만족합니다.
- `name` UQ: 같은 회사가 두 번 등록되는 것을 막습니다.

**한계: 회사 이름으로 회사를 구분합니다**
- 회사를 확실하게 구분하는 값은 사업자등록번호입니다. 하지만 이 시스템의 입력은 채용공고 원문뿐이고, 공고 원문에는 사업자등록번호가 거의 나오지 않습니다. 그래서 지금 얻을 수 있는 값 가운데 가장 나은 식별자인 `name`에 UNIQUE를 걸었습니다.
- 이 때문에 생기는 문제는 두 가지입니다.
  - 이름이 같은 서로 다른 회사(동명 법인)를 따로 등록할 수 없습니다. 두 회사가 한 행으로 합쳐집니다.
  - 같은 회사가 공고마다 다르게 표기되면(`(주)카카오`, `카카오`, `Kakao Corp.`) 서로 다른 회사로 등록됩니다. 이 문제는 저장하기 전에 회사 이름을 정규화해서(법인 표기 제거, 공백과 대소문자 통일) 줄입니다.
- **실서비스라면 사업자등록번호로 구분합니다.** `business_registration_no VARCHAR(10)` 열을 NN, UQ로 추가해 이 열을 회사의 실제 식별자로 쓰고, `name`의 UQ는 없앱니다. 사업자등록번호는 기업 회원가입 정보나 공공 API(국세청 사업자등록 상태조회)에서 받아 옵니다.

### 2.2 `job_postings` (채용공고)

| 열 | 타입 | 제약 |
|---|---|---|
| posting_id | BIGINT | PK |
| company_id | BIGINT | NN, FK → companies.company_id |
| title | VARCHAR(300) | NN |
| source_hash | VARCHAR(1000) | NN, UQ (원문의 SHA-256 해시, `sha256:<64자리 16진수>`) |
| raw_text | TEXT | NN (LLM에 넣은 공고 원문) |
| location | VARCHAR(200) | NULL 허용 (근무지, 예: `서울 강남구`. 원문에 근무지가 없으면 NULL) |
| summary | TEXT | NN (3줄 요약, 줄바꿈 `\n`으로 구분), **CK `array_length(string_to_array(summary, E'\n'), 1) = 3`** |
| min_experience_years | SMALLINT | NN, 기본값 0, **CK `min_experience_years >= 0`** |
| max_experience_years | SMALLINT | NULL 허용(상한 없음), **CK `max_experience_years IS NULL OR max_experience_years >= min_experience_years`** |
| status | VARCHAR(20) | NN, 기본값 `'needs_review'`, **CK `status IN ('needs_review', 'approved')`**, **IX** |
| created_at | TIMESTAMPTZ | NN |
| updated_at | TIMESTAMPTZ | NN |

인덱스
- `ix_job_postings_status (status)`: 검토 대기 목록과 승인된 공고 목록을 조회할 때 씁니다.
- `ix_job_postings_company_id (company_id)`: FK 조인용입니다. PostgreSQL은 FK에 인덱스를 자동으로 만들지 않습니다.

**왜 이렇게 나눴나**
- **1NF**: 기술 목록을 `"Python, Django, AWS"` 같은 문자열 한 칸에 넣지 않습니다. 그런 열은 값이 원자적이지 않습니다. 기술별로 필수와 우대를 구분할 수도 없고, 기술로 검색하려면 `LIKE '%Java%'`를 써야 해서 `JavaScript`까지 잘못 걸립니다. 그래서 기술은 `job_posting_skills`로 뺐습니다.
- **3NF**: 회사 이름 같은 회사 속성은 두지 않고 `company_id`만 둡니다(2.1 참고).
- 경력 범위는 공고 하나에 한 쌍만 있고 `posting_id`에 직접 종속합니다. 그래서 별도 표로 빼지 않았습니다.
- **근무지(`location`)**: 공고 하나에 하나이고 `posting_id`에 직접 종속하므로 이 표의 열로 두었습니다. 회사 본사 주소가 아니라 공고마다 정해지는 값이라 `companies`에 두지 않았습니다. 같은 회사라도 공고마다 근무지가 다를 수 있습니다. 근무지가 여러 곳인 공고(`서울 / 판교`)는 원문 표기 그대로 한 값으로 저장합니다. 근무지별 필터링이 필요해지면 그때 1NF에 맞춰 `posting_locations(posting_id FK, location)` 표로 분리합니다.
- **3줄 요약(`summary`)**: `summary_line1`~`summary_line3` 세 열로 나누지 않았습니다. 같은 성격의 값을 번호 붙은 열로 늘어놓으면 반복 그룹이 되어 1NF에 어긋나기 때문입니다. 요약은 줄 단위로 검색하거나 집계하지 않고 항상 통째로 보여 주는 문장이므로 TEXT 한 칸에 원자값으로 저장합니다. "정확히 3줄"이라는 조건은 CHECK 제약으로 DB가 직접 보장합니다.
- **NULL 허용 여부**: 공고는 LLM 추출이 성공한 뒤에만 한 번에 저장합니다(4장). 그래서 저장 시점에는 요약이 항상 있으므로 `summary`는 NOT NULL입니다. LLM 응답 형식도 요약을 정확히 3줄로 강제합니다. 반면 `location`은 원문에 근무지가 없는 공고가 실제로 있으므로 NULL을 허용합니다. 빈 문자열이나 `미기재` 같은 자리표시값을 넣지 않고 NULL로 "값 없음"을 나타냅니다.
- `max_experience_years`의 NULL은 "상한 없음"(예: "3년 이상")을 뜻합니다. CHECK 식이 NULL을 허용하도록 `IS NULL OR` 조건을 함께 넣었습니다. "경력 무관"은 `min = 0, max = NULL`로 표현합니다.
- `status`는 사람이 승인하는 업무 상태입니다. 추출 기록에서 계산해 낼 수 있는 값이 아니므로 파생 열이 아니고, 따라서 3NF 위반도 아닙니다. 값은 두 가지뿐이고 앞으로도 늘어날 가능성이 낮아 별도 코드표 대신 CHECK로 제한했습니다.
- `source_hash` UQ: 같은 원문을 두 번 저장하지 않도록 막습니다. `POST /postings/extract`는 원문만 받으므로 줄 끝 공백을 정리한 원문의 SHA-256 해시를 넣습니다. 같은 원문이 다시 들어오면 LLM을 부르기 전에 409를 돌려줘 비용도 아낍니다. 처음 설계에서는 열 이름이 `source_url`이었지만, 실제로 들어가는 값이 URL이 아니라 해시여서 이름을 바꿨습니다(0002). 공고 URL을 함께 받게 되면 `source_url`을 별도 열로 추가합니다.

### 2.3 `skills` (기술)

| 열 | 타입 | 제약 |
|---|---|---|
| skill_id | BIGINT | PK |
| name | VARCHAR(100) | NN, UQ (소문자로 정규화한 표준 이름, 예: `postgresql`) |

**왜 분리했나**
- 공고와 프로필이 같은 기술 사전을 참조해야 `skill_id`끼리 비교해서 매칭할 수 있습니다. 문자열로 비교하면 `React`, `react`, `React.js`가 서로 다른 값이 됩니다.
- 기술 이름을 연결표에 넣으면 `(posting_id, skill_id) → skill_id → name`처럼 키의 일부에만 종속하는 열이 생깁니다. 이는 **부분 종속**이므로 2NF 위반입니다. 그래서 기술 속성은 이 표에만 둡니다.
- 처음 설계에는 분류 열 `category`가 있었지만, 채울 방법도 쓰는 API도 없어 지웠습니다(0002). 기술 분류가 필요해지면 열로 다시 추가합니다. 분류에 설명이나 정렬 순서 같은 속성까지 생기면 `skill_categories` 표로 분리합니다.
- 별칭(`React.js` → `react`)을 DB에서 관리해야 하면 `skill_aliases(alias UQ NN, skill_id FK NN)`를 추가하면 됩니다. 이번 범위에서는 제외했습니다.

### 2.4 `job_posting_skills` (공고–기술 연결)

| 열 | 타입 | 제약 |
|---|---|---|
| posting_id | BIGINT | PK(복합) 1번째, NN, FK → job_postings ON DELETE CASCADE |
| skill_id | BIGINT | PK(복합) 2번째, NN, FK → skills, **IX** |
| requirement_type | VARCHAR(10) | NN, **CK `requirement_type IN ('required', 'preferred')`** |

- UNIQUE: 복합 PK `(posting_id, skill_id)`가 UNIQUE 역할을 합니다. 한 공고에서 같은 기술은 필수 또는 우대 중 하나로만 들어갑니다.
- 인덱스
  - `ix_job_posting_skills_skill_id (skill_id, requirement_type)`: "이 기술을 필수로 요구하는 공고" 같은 역방향 조회와 매칭에 씁니다. 복합 PK는 `posting_id`가 앞에 오므로 `skill_id`만으로 조회할 때는 PK 인덱스를 쓸 수 없습니다. 그래서 따로 만들었습니다.

**왜 이렇게 나눴나**
- 공고와 기술의 N:M 관계를 푸는 연결표입니다. 1NF를 만족하도록 행 하나에 기술 하나만 둡니다.
- `requirement_type`은 공고 하나와 기술 하나가 **함께** 정해야 결정되는 값입니다. 같은 Docker라도 A 공고에서는 필수이고 B 공고에서는 우대일 수 있습니다. 따라서 이 열은 복합키 전체에 종속하며 2NF를 만족합니다. `job_postings`나 `skills` 어느 한쪽에 둘 수 없는 이유도 이것입니다.
- 필수와 우대를 `required_skills`, `preferred_skills` 두 표로 나누지 않았습니다. 그렇게 나누면 같은 기술이 두 표에 동시에 들어가는 모순을 제약 하나로 막을 수 없습니다. 지금 구조에서는 복합 PK가 그 모순을 막습니다.

### 2.5 `candidate_profiles` (구직자 프로필)

| 열 | 타입 | 제약 |
|---|---|---|
| profile_id | BIGINT | PK |
| display_name | VARCHAR(100) | NN |
| experience_years | SMALLINT | NN, **CK `experience_years >= 0`** |
| created_at | TIMESTAMPTZ | NN |

**왜 이렇게 나눴나**
- 보유 기술은 여러 개이므로 열에 넣지 않고 `profile_skills`로 분리했습니다(1NF).
- 나머지 열은 모두 `profile_id`에만 종속합니다. 다른 일반 열을 거쳐 결정되는 열이 없으므로 3NF입니다.
- 매칭할 때는 `experience_years`를 공고의 `min/max_experience_years`와 비교합니다.
- 처음 설계에는 `email`(UQ, NULL 허용)이 있었지만, 프로필 API가 받지 않아 지웠습니다(0002). 개인정보를 쓰지 않는 열에 보관하지 않는다는 이유도 있습니다. 로그인이나 연락 기능이 생기면 그때 추가합니다.

### 2.6 `profile_skills` (프로필–기술 연결)

| 열 | 타입 | 제약 |
|---|---|---|
| profile_id | BIGINT | PK(복합) 1번째, NN, FK → candidate_profiles ON DELETE CASCADE |
| skill_id | BIGINT | PK(복합) 2번째, NN, FK → skills, **IX** |

- UNIQUE: 복합 PK `(profile_id, skill_id)`. 한 프로필에 같은 기술이 두 번 들어가지 않습니다.
- 인덱스: `ix_profile_skills_skill_id (skill_id)`. "이 기술을 가진 구직자" 조회와 공고–프로필 매칭 조인에 씁니다.

**왜 이렇게 나눴나**
- 프로필과 기술의 N:M 관계를 푸는 연결표입니다. 키 외에 다른 열이 없으므로 부분 종속도 이행 종속도 생기지 않습니다.
- 숙련도나 사용 연수가 필요해지면 이 표에 열로 추가합니다. 그런 값은 "이 사람이 이 기술을" 다루는 정도이므로 복합키 전체에 종속하고, 따라서 2NF가 유지됩니다.

### 2.7 `llm_extractions` (LLM 추출 기록)

| 열 | 타입 | 제약 |
|---|---|---|
| extraction_id | BIGINT | PK |
| posting_id | BIGINT | NN, FK → job_postings ON DELETE CASCADE |
| attempt_no | INT | NN, **CK `attempt_no >= 1`** |
| model_name | VARCHAR(100) | NN |
| prompt_version | VARCHAR(50) | NN |
| raw_response | TEXT | NN (LLM이 돌려준 응답 원문 그대로) |
| input_tokens | INT | NN, **CK `input_tokens >= 0`** |
| output_tokens | INT | NN, **CK `output_tokens >= 0`** |
| created_at | TIMESTAMPTZ | NN |

- UNIQUE: `uq_llm_extractions_posting_attempt (posting_id, attempt_no)`. 같은 공고의 n번째 시도는 하나만 있습니다. 이 인덱스는 `posting_id`가 앞에 오므로 FK 조인용 인덱스 역할도 합니다.

**왜 이렇게 나눴나**
- 공고 하나를 여러 번 재추출할 수 있으므로(모델 교체, 프롬프트 수정, 검증 실패 후 재시도) 1:N 관계로 공고 표와 분리했습니다. 추출 결과를 공고 표에 덮어쓰면 이전 시도의 기록이 사라집니다.
- **raw_response**: 감사와 재현을 위해 응답 원문을 보관합니다. DB가 내부를 쪼개서 다루는 값이 아니고, 문서 하나를 통째로 다루는 원자값으로 봅니다. 구조화한 결과는 이미 `job_posting_skills`와 경력 열에 정규화되어 들어가 있습니다.
- **검증 문제**: 이 표에 두지 않고 `extraction_issues` 표로 분리했습니다(2.8 참고).
- **토큰 수**: `input_tokens`와 `output_tokens`만 저장하고 `total_tokens`는 저장하지 않습니다. 합계는 두 열에서 계산할 수 있는 파생값이므로 저장하면 이행 종속이 생기고, 두 값이 어긋날 위험도 있습니다. 합계는 조회할 때 `input_tokens + output_tokens`로 계산합니다.
- `passed BOOLEAN` 열도 같은 이유로 두지 않았습니다. 통과 여부는 이 시도에 연결된 `extraction_issues` 행이 없는지(`NOT EXISTS`)로 판단합니다.
- `model_name`과 `prompt_version`은 문자열로 둡니다. 모델 단가 같은 속성을 함께 관리해야 하면 `llm_models` 표로 분리해 이행 종속을 없애면 됩니다.

### 2.8 `extraction_issues` (추출 검증 문제)

| 열 | 타입 | 제약 |
|---|---|---|
| id | BIGINT | PK |
| extraction_id | BIGINT | NN, FK → llm_extractions.extraction_id **ON DELETE CASCADE**, **IX** |
| issue_type | `extraction_issue_type` (ENUM) | NN |
| field_name | VARCHAR(100) | NN (문제가 된 항목, 예: `required_skills`, `min_experience_years`) |
| detail | VARCHAR(500) | NN (설명, 예: `원문에 'Kubernetes' 없음`) |

ENUM `extraction_issue_type`

| 값 | 뜻 |
|---|---|
| `hallucinated_skill` | 원문에 없는 기술을 LLM이 만들어 냄 |
| `career_not_in_source` | 원문에 근거가 없는 경력 범위를 추출함 |
| `missing_required_field` | 응답에 반드시 있어야 할 항목이 빠짐 |
| `duplicate_skill_type` | 같은 기술이 필수와 우대에 동시에 들어감 |

- 열 이름: FK가 가리키는 열(`llm_extractions.extraction_id`)과 같은 이름을 씁니다. 처음에는 `extraction_log_id`였지만, 참조하는 열과 이름이 달라 조인 조건을 읽기 어려워 바꿨습니다(0002).
- UNIQUE: `uq_extraction_issues (extraction_id, issue_type, field_name, detail)`. 같은 시도에서 같은 문제가 두 번 기록되지 않도록 막습니다. 한 시도에서 지어낸 기술이 여러 개면 `detail`이 서로 다르므로 각각 한 행씩 들어갑니다. `detail`을 TEXT가 아닌 VARCHAR(500)으로 둔 이유는 B-tree 인덱스 키 크기 제한 때문입니다.
- 인덱스: `ix_extraction_issues_extraction_id (extraction_id)`. 추출 시도 하나의 문제 목록을 조회할 때와 CASCADE 삭제 때 씁니다. 위 UNIQUE 인덱스도 `extraction_id`가 맨 앞에 와서 같은 조회에 쓰일 수 있지만, FK 조회용 인덱스임이 드러나도록 따로 두었습니다.

**왜 분리했나**
- **1NF**: 시도 한 번에 검증 문제가 여러 개 나올 수 있습니다. 이를 `llm_extractions`의 JSONB 한 칸에 배열로 넣으면 한 칸에 값이 여러 개 들어가는 반복 그룹이 되어 1NF를 위반합니다. 문제 하나를 한 행으로 두면 칸마다 값이 하나씩만 들어갑니다.
- **문제 유형별 집계**: 프롬프트와 모델을 개선하려면 "어떤 문제가 얼마나 자주 나오는가"를 봐야 합니다. 행으로 나누면 `GROUP BY issue_type`, `GROUP BY field_name`으로 바로 집계할 수 있고, `llm_extractions`와 조인하면 `prompt_version`별·`model_name`별 환각 비율도 비교할 수 있습니다. JSONB였다면 배열을 펼치는 처리(`jsonb_array_elements`)를 거쳐야 하고, 값의 형식도 DB가 검사하지 못합니다.
- **ENUM**: 문제 유형을 정해진 네 가지로 제한해 `hallucinated_skill`과 `hallucinatedSkill` 같은 표기 차이로 집계가 갈라지는 일을 막습니다. 유형이 늘어나면 `ALTER TYPE ... ADD VALUE`로 추가합니다. 유형에 심각도 같은 속성이 생기면 ENUM 대신 `issue_types` 코드 표로 바꿔야 합니다. 그 속성을 이 표에 두면 `issue_type → 심각도` 이행 종속이 생기기 때문입니다.
- **CASCADE**: 검증 문제는 추출 시도에 딸린 기록이라 시도 없이는 의미가 없습니다. 그래서 시도를 지우면 함께 지워지도록 했습니다.
- **2NF, 3NF**: 단일 PK `id`이고, `issue_type`, `field_name`, `detail`은 모두 문제 한 건(`id`)에만 종속합니다. 일반 열끼리 서로를 결정하지 않으므로 3NF입니다.

---

## 3. 제약 · 인덱스 요약

| 표 | PK | FK | UNIQUE | CHECK | 인덱스 |
|---|---|---|---|---|---|
| companies | company_id | – | name | – | (PK, UQ 자동) |
| job_postings | posting_id | company_id | source_hash | min ≥ 0 / max IS NULL OR max ≥ min / status ∈ {needs_review, approved} / summary는 정확히 3줄 | status, company_id |
| skills | skill_id | – | name | – | (PK, UQ 자동) |
| job_posting_skills | (posting_id, skill_id) | posting_id, skill_id | 복합 PK | requirement_type ∈ {required, preferred} | (skill_id, requirement_type) |
| candidate_profiles | profile_id | – | – | experience_years ≥ 0 | (PK 자동) |
| profile_skills | (profile_id, skill_id) | profile_id, skill_id | 복합 PK | – | skill_id |
| llm_extractions | extraction_id | posting_id | (posting_id, attempt_no) | attempt_no ≥ 1 / tokens ≥ 0 | (UQ가 posting_id 조회 겸용) |
| extraction_issues | id | extraction_id (CASCADE) | (extraction_id, issue_type, field_name, detail) | issue_type은 ENUM 4종 | extraction_id |

제약 이름은 `{종류}_{표}_{열 또는 규칙}` 규칙을 따릅니다(예: `ck_job_postings_status_valid`, `uq_job_postings_source_hash`).

## 4. 데이터 흐름

1. 같은 원문이 이미 있는지 `source_hash`로 확인합니다. 있으면 LLM을 부르지 않고 409를 돌려줍니다.
2. LLM으로 추출하고 원문과 대조해 검증합니다. LLM 호출이 실패하면 아무것도 저장하지 않습니다.
3. 아래를 **한 트랜잭션으로** 저장합니다. 공고는 추출이 끝난 뒤에만 생기므로 요약 없는 공고가 없습니다.
   - `job_postings`: 경력 범위, 근무지, 3줄 요약과 상태. 검증 문제가 있으면 `needs_review`, 없으면 `approved`입니다.
   - `job_posting_skills`: 필수·우대 기술.
   - `llm_extractions`: 원본 응답과 토큰 수.
   - `extraction_issues`: 검증 문제를 한 건당 한 행씩.
4. `needs_review` 공고는 사람이 검토한 뒤 `status`를 `'approved'`로 바꿉니다.
5. 매칭은 `profile_skills.skill_id = job_posting_skills.skill_id`로 조인합니다.
   - 두 표의 `skill_id` 인덱스를 사용합니다.
   - 대상은 `status = 'approved'`인 공고로 한정하며, 이때 `status` 인덱스를 사용합니다.

## 5. 변경 이력

| 마이그레이션 | 내용 | 이유 |
|---|---|---|
| `0001_initial` | 표 8개, ENUM `extraction_issue_type` 생성 | 처음 설계 |
| `0002_review_fixes` | `job_postings.source_url` → `source_hash` | 실제로 들어가는 값이 URL이 아니라 원문 해시 |
| | `job_postings.summary` NOT NULL, CHECK에서 `IS NULL OR` 제거 | 공고는 추출 후에만 저장되므로 요약이 항상 있음 |
| | `companies.website_url`, `candidate_profiles.email`, `skills.category` 삭제 | 채우는 곳도 읽는 곳도 없는 열 |
| | `extraction_issues.extraction_log_id` → `extraction_id` (FK·인덱스 이름 포함) | 참조하는 열과 같은 이름으로 통일 |
| | CHECK 제약 9개 이름 바로잡기 | 0001에서 이름 규칙이 두 번 적용돼 `ck_job_postings_ck_job_postings_status_valid`처럼 만들어졌고, 두 개는 63자를 넘어 잘림. 0001은 이미 적용된 마이그레이션이라 고치지 않고 0002에서 바꿈 |

`0002`를 되돌리면(`alembic downgrade 0001_initial`) 지운 세 열은 빈 값(NULL)으로 다시 생깁니다. 지운 데이터는 복구되지 않습니다.
