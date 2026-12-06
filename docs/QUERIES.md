# 주요 SQL

매칭 점수와 기술 순위는 ORM 반복문이 아니라 SQL 한 번으로 계산합니다. 아래 SQL은 코드에 있는 것과 같습니다.

| 기능 | API | 코드 |
|---|---|---|
| 1. 프로필-공고 매칭 | `GET /profiles/{id}/matches` | [app/repositories/profile_repository.py](../app/repositories/profile_repository.py) `MATCHES_SQL` |
| 2. 기술 수요 순위 | `GET /stats/skills` | [app/repositories/stats_repository.py](../app/repositories/stats_repository.py) `SKILL_STATS_SQL` |
| 3. 공고·프로필 조회 | `GET /postings`, `GET /postings/{id}`, `GET /profiles/{id}` | SQLAlchemy `selectinload` |

SQL을 바꾸면 이 문서도 함께 고칩니다.

---

## 1. 프로필-공고 매칭

### 점수 규칙 (100점 만점)

| 항목 | 점수 | 비고 |
|---|---|---|
| 필수 기술 | 일치한 필수 기술 수 ÷ 공고의 필수 기술 수 × 70 | 공고에 필수 기술이 없으면 **0** |
| 우대 기술 | 일치한 우대 기술 수 ÷ 공고의 우대 기술 수 × 20 | 공고에 우대 기술이 없으면 20 |
| 경력 | 프로필 경력이 공고의 `min ≤ 경력 ≤ max` 안이면 10 | `max`가 NULL이면 상한 없음 |

- 대상은 `status = 'approved'`인 공고뿐입니다.
- 총점은 소수 첫째 자리까지 반올림하고, 높은 순으로 `LIMIT` 개를 돌려줍니다.
- 0으로 나누기는 `CASE WHEN ... total = 0`으로 피합니다. 이때 필수와 우대는 다르게 처리합니다.

#### 필수 기술이 0개인 공고는 필수 점수 0점

예전에는 "요구한 것을 모두 갖췄다"고 보고 70점 만점을 줬습니다. 코드 리뷰를 받고 0점으로 바꿨습니다. 이유는 셋입니다.

1. **매칭 근거가 없습니다.** 필수 점수는 "이 공고가 요구하는 기술을 얼마나 갖췄나"를 재는 항목입니다. 비교할 필수 기술이 없으면 잰 것이 없으므로, 그 항목에서 점수를 받을 근거도 없습니다.
2. **순위가 왜곡됩니다.** 만점을 주면 필수 기술이 없는 공고는 프로필과 상관없이 필수 점수 70점을 받습니다. 필수 4개 중 3개가 맞는 공고(52.5점)보다 높고, 기술이 하나도 없는 프로필도 마찬가지입니다. 점수의 70%를 차지하는 항목이 프로필에 맞는 공고를 가려내지 못하게 됩니다.
3. **추출 누락일 가능성이 큽니다.** 개발 직군 공고에 필수 기술이 하나도 없다면 원문에 정말 없을 수도 있지만, LLM이 기술을 빠뜨렸을 수도 있습니다. 근거가 불확실한 공고를 위로 올리기보다 아래에 두는 쪽이 안전합니다.

우대 기술이 0개일 때는 그대로 20점 만점입니다. 우대 사항은 원래 없는 공고가 흔합니다. 이때 0점을 주면, 우대 사항을 적지 않았다는 이유만으로 필수 기술이 다 맞는 공고가 손해를 봅니다.

### SQL

```sql
WITH me AS (
    SELECT profile_id, experience_years
    FROM candidate_profiles
    WHERE profile_id = :profile_id
),
my_skills AS (
    SELECT skill_id
    FROM profile_skills
    WHERE profile_id = :profile_id
),
skill_match AS (
    SELECT
        jps.posting_id,
        COUNT(*)           FILTER (WHERE jps.requirement_type = 'required')  AS required_total,
        COUNT(ms.skill_id) FILTER (WHERE jps.requirement_type = 'required')  AS required_matched,
        COUNT(*)           FILTER (WHERE jps.requirement_type = 'preferred') AS preferred_total,
        COUNT(ms.skill_id) FILTER (WHERE jps.requirement_type = 'preferred') AS preferred_matched,
        array_agg(s.name ORDER BY s.name)
            FILTER (WHERE ms.skill_id IS NOT NULL)                                  AS matched_skills,
        array_agg(s.name ORDER BY s.name)
            FILTER (WHERE jps.requirement_type = 'required' AND ms.skill_id IS NULL) AS missing_required_skills
    FROM job_postings jp
    JOIN job_posting_skills jps ON jps.posting_id = jp.posting_id
    JOIN skills s               ON s.skill_id = jps.skill_id
    LEFT JOIN my_skills ms      ON ms.skill_id = jps.skill_id
    WHERE jp.status = 'approved'
    GROUP BY jps.posting_id
),
scored AS (
    SELECT
        jp.posting_id,
        c.name                                   AS company_name,
        jp.title,
        jp.location,
        jp.min_experience_years,
        jp.max_experience_years,
        COALESCE(sm.required_total, 0)           AS required_total,
        COALESCE(sm.required_matched, 0)         AS required_matched,
        COALESCE(sm.preferred_total, 0)          AS preferred_total,
        COALESCE(sm.preferred_matched, 0)        AS preferred_matched,
        COALESCE(sm.matched_skills, '{}')        AS matched_skills,
        COALESCE(sm.missing_required_skills, '{}') AS missing_required_skills,
        CASE WHEN COALESCE(sm.required_total, 0) = 0 THEN 0.0
             ELSE 70.0 * sm.required_matched / sm.required_total
        END                                      AS required_score,
        CASE WHEN COALESCE(sm.preferred_total, 0) = 0 THEN 20.0
             ELSE 20.0 * sm.preferred_matched / sm.preferred_total
        END                                      AS preferred_score,
        CASE WHEN me.experience_years >= jp.min_experience_years
              AND (jp.max_experience_years IS NULL OR me.experience_years <= jp.max_experience_years)
             THEN 10.0 ELSE 0.0
        END                                      AS career_score
    FROM job_postings jp
    CROSS JOIN me
    JOIN companies c          ON c.company_id = jp.company_id
    LEFT JOIN skill_match sm  ON sm.posting_id = jp.posting_id
    WHERE jp.status = 'approved'
)
SELECT
    scored.*,
    ROUND(required_score + preferred_score + career_score, 1) AS score
FROM scored
ORDER BY score DESC, posting_id DESC
LIMIT :limit
```

### 단계별 설명

**`me`, `my_skills`**: 프로필의 경력과 보유 기술 ID를 한 번만 읽습니다. 기술은 이름이 아니라 `skill_id`로 비교합니다. 프로필과 공고 모두 저장할 때 기술 이름을 같은 규칙으로 표준화하므로(`파이썬` → `python`) ID만 비교하면 됩니다.

**`skill_match`: 공고별 일치 개수 (JOIN + GROUP BY)**

- `job_postings`(approved만) → `job_posting_skills` → `skills`를 JOIN하면 "approved 공고가 요구하는 기술" 한 줄씩이 나옵니다.
- 여기에 `my_skills`를 **LEFT JOIN**합니다. 내가 가진 기술이면 `ms.skill_id`에 값이 들어가고, 없으면 NULL입니다.
- `GROUP BY jps.posting_id`로 공고마다 한 줄로 모읍니다.
  - `COUNT(*)`는 행 수, 즉 공고가 요구하는 기술 수입니다.
  - `COUNT(ms.skill_id)`는 NULL을 세지 않으므로 일치한 기술 수입니다.
  - `FILTER (WHERE requirement_type = ...)`로 필수와 우대를 한 번의 GROUP BY 안에서 따로 셉니다. 그래서 필수용, 우대용 쿼리를 따로 돌릴 필요가 없습니다.
  - `array_agg(...) FILTER (...)`로 일치한 기술과 부족한 필수 기술 이름 목록도 같은 GROUP BY에서 만듭니다. 응답에 넣을 목록을 얻으려고 공고마다 다시 조회하지 않습니다.

**`scored`: 점수 계산**

- 기술이 하나도 연결되지 않은 approved 공고도 결과에 나오도록 `skill_match`를 **LEFT JOIN**하고, 비어 있는 값은 `COALESCE`로 0이나 빈 배열로 바꿉니다.
- `70.0 * matched / total`처럼 소수 리터럴을 앞에 두어 정수 나눗셈(2/4 = 0)이 아니라 numeric 나눗셈이 되게 합니다.
- `CROSS JOIN me`는 프로필 한 줄을 모든 공고 줄에 붙여 경력을 비교하는 데 씁니다.

**마지막 SELECT**: 총점을 반올림하고, 정렬과 `LIMIT`까지 DB에서 끝냅니다. 같은 점수면 최근 공고(`posting_id`가 큰 쪽)가 먼저 나옵니다.

### N+1 문제를 피한 방식

N+1은 "공고 목록을 1번 조회한 뒤, 공고마다 기술을 다시 조회"하는 식으로 쿼리 수가 공고 수(N)에 비례해 늘어나는 문제입니다. 파이썬에서 공고를 전부 불러와 반복문으로 일치 개수를 세면 이렇게 됩니다.

이 API는 공고가 몇 개든 **매칭 SQL 1번**과 프로필 존재 확인 1번, 모두 2번만 쿼리합니다. 점수 정렬과 `LIMIT`도 DB에서 하므로 상위 N개만 애플리케이션으로 넘어옵니다.

### 쓰이는 인덱스

| 조건 | 인덱스 |
|---|---|
| `profile_skills.profile_id = :profile_id` | `pk_profile_skills (profile_id, skill_id)`: 선두 열이 profile_id |
| `job_postings.status = 'approved'` | `ix_job_postings_status` |
| `job_posting_skills.posting_id = jp.posting_id` | `pk_job_posting_skills (posting_id, skill_id)` |
| `jps.skill_id = ms.skill_id` | `ix_job_posting_skills_skill_id (skill_id, requirement_type)` |

데이터가 적으면 PostgreSQL은 인덱스 대신 순차 스캔을 고를 수 있습니다. 실제 실행 계획은 psql에서 값을 넣어 확인합니다.

```sql
EXPLAIN ANALYZE
WITH me AS (...)  -- 위 SQL에서 :profile_id, :limit을 실제 값으로 바꿔 실행
```

### 예시

경력 4년, 기술 `python, fastapi, docker, sql`인 프로필과 샘플 1번 공고(필수 `django, fastapi, postgresql, python` / 우대 `aws, docker, redis` / 경력 3~7년)를 비교하면 다음과 같습니다.

| 항목 | 계산 | 점수 |
|---|---|---|
| 필수 | 2 / 4 × 70 | 35.0 |
| 우대 | 1 / 3 × 20 | 6.7 |
| 경력 | 4년은 3~7년 안 | 10.0 |
| 총점 | | **51.7** |

- `matched_skills`: `docker, fastapi, python`
- `missing_required_skills`: `django, postgresql`

---

## 2. 기술 수요 순위

approved 공고에서 많이 요구하는 기술 순위입니다.

```sql
SELECT
    s.name                                                         AS skill,
    COUNT(*)                                                       AS posting_count,
    COUNT(*) FILTER (WHERE jps.requirement_type = 'required')      AS required_count,
    COUNT(*) FILTER (WHERE jps.requirement_type = 'preferred')     AS preferred_count
FROM job_postings jp
JOIN job_posting_skills jps ON jps.posting_id = jp.posting_id
JOIN skills s               ON s.skill_id = jps.skill_id
WHERE jp.status = 'approved'
GROUP BY s.skill_id, s.name
ORDER BY posting_count DESC, required_count DESC, s.name
LIMIT :limit
```

- `job_posting_skills`의 PK가 `(posting_id, skill_id)`이므로 한 공고에서 같은 기술은 한 줄뿐입니다. 그래서 `COUNT(*)`가 곧 그 기술을 요구하는 공고 수입니다.
- `posting_count`는 필수와 우대를 합친 공고 수이고, `FILTER`로 필수·우대 건수를 함께 보여 줍니다.
- 순위 기준은 공고 수입니다. 같으면 필수로 요구한 공고가 많은 기술이 먼저, 그것도 같으면 이름 순입니다.
- `GROUP BY`에 `s.name`만 두지 않고 `s.skill_id`를 함께 둔 이유는 기술 단위로 묶는다는 뜻을 분명히 하기 위해서입니다(`name`도 UNIQUE라 결과는 같습니다).
- needs_review 공고는 아직 사람이 확인하지 않아 환각 기술이 섞여 있을 수 있으므로 세지 않습니다.

---

## 3. 공고·프로필 조회 (ORM)

나머지 조회는 SQLAlchemy ORM으로 하되, 연관 데이터를 `selectinload`로 미리 읽어 쿼리 수가 데이터 수에 따라 늘지 않게 했습니다.

| API | 쿼리 | 쿼리 수 |
|---|---|---|
| `GET /postings` | 공고 목록 1번 + 회사 `WHERE company_id IN (...)` 1번 | 2번 (공고 수와 무관) |
| `GET /postings/{id}` | 공고, 회사, 공고-기술, 기술, 추출 기록, 검증 문제를 각각 `IN (...)`으로 1번씩 | 6번 (고정) |
| `GET /profiles/{id}` | 프로필, 프로필-기술, 기술 | 3번 (고정) |

`selectinload` 없이 `posting.company.name`을 반복문에서 읽으면 공고마다 회사 조회가 한 번씩 더 나가는 N+1이 됩니다.
