# jobfit-api

채용공고 요약·매칭 API 포트폴리오 프로젝트.

## 서비스 설명

- 채용공고 원문을 넣으면 LLM이 회사명, 직무명, 경력 범위, 근무지, 필수 기술, 우대 기술, 3줄 요약을 JSON으로 추출해 DB에 저장한다.
- AI 추출 결과는 원문과 대조해 검증하고, 문제가 있으면 "확인 필요" 상태로 저장한다.
- 구직자 프로필(경력, 보유 기술)을 등록하면 공고와의 매칭 점수를 SQL로 계산해 순위대로 보여 준다.

## 기술 스택

- Python 3.11+
- FastAPI
- PostgreSQL
- SQLAlchemy 2.0
- Alembic
- Pydantic v2
- pytest
- Anthropic 또는 OpenAI API

## 규칙

- 서버는 Router / Service / Repository 3계층으로 나눈다.
- API 키와 DB 주소는 `.env`에 두고, `.env`는 `.gitignore`에 넣는다. `.env.example`은 만든다.
- 각 단계가 끝나면 무엇을 만들었는지, 사용자가 확인할 방법을 알려 준다.
- 사용자가 요청하지 않은 기능은 만들지 않는다.
