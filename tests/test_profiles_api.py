"""프로필, 매칭, 기술 통계 API 통합 테스트. TEST_DATABASE_URL이 있어야 돈다.

샘플 공고(mock 추출 결과)
- 1번 approved: 필수 django, fastapi, postgresql, python / 우대 aws, docker, redis / 경력 3~7년
- 2번 approved: 필수 kafka, python, sql / 우대 airflow, aws, gcp, kubernetes / 경력 5년 이상
- 3번 needs_review: 필수 docker, git, react, typescript / 우대 jest, next.js / 경력 1~3년
"""

import pytest
from fastapi.testclient import TestClient

from tests.helpers import post_sample

PROFILE = {"name": "테스트 구직자", "career_years": 4, "skills": ["Python", "fastapi", "도커", "SQL", "python"]}


@pytest.fixture
def posting_ids(client: TestClient) -> dict[str, int]:
    return {
        name: post_sample(client, f"{name}.txt").json()["id"]
        for name in ("posting_1_backend", "posting_2_data", "posting_3_needs_review")
    }


def create_profile(client: TestClient, body: dict = PROFILE) -> int:
    response = client.post("/profiles", json=body)
    assert response.status_code == 201
    return response.json()["id"]


def test_create_and_get_profile_normalizes_skills(client: TestClient) -> None:
    profile_id = create_profile(client)

    body = client.get(f"/profiles/{profile_id}").json()
    assert body["name"] == "테스트 구직자"
    assert body["career_years"] == 4
    assert body["skills"] == ["docker", "fastapi", "python", "sql"]


def test_matches_are_scored_in_sql(client: TestClient, posting_ids: dict[str, int]) -> None:
    profile_id = create_profile(client)

    matches = client.get(f"/profiles/{profile_id}/matches").json()["matches"]

    # needs_review인 3번 공고는 대상이 아니다.
    assert [m["posting_id"] for m in matches] == [posting_ids["posting_1_backend"], posting_ids["posting_2_data"]]

    first, second = matches
    # 1번: 필수 2/4 × 70 = 35, 우대 1/3 × 20 = 6.67, 경력 4년은 3~7년 안 → 10
    assert first["score"] == pytest.approx(51.7)
    assert first["score_detail"] == {"required": 35.0, "preferred": 6.7, "career": 10.0}
    assert (first["required_matched"], first["required_total"]) == (2, 4)
    assert first["matched_skills"] == ["docker", "fastapi", "python"]
    assert first["missing_required_skills"] == ["django", "postgresql"]

    # 2번: 필수 2/3 × 70 = 46.67, 우대 0/4 → 0, 경력 4년은 5년 이상에 못 미침 → 0
    assert second["score"] == pytest.approx(46.7)
    assert second["score_detail"]["career"] == 0.0
    assert second["missing_required_skills"] == ["kafka"]


def test_matches_limit_and_approved_posting_appears(client: TestClient, posting_ids: dict[str, int]) -> None:
    profile_id = create_profile(client)
    client.patch(f"/postings/{posting_ids['posting_3_needs_review']}/approve")

    matches = client.get(f"/profiles/{profile_id}/matches", params={"limit": 10}).json()["matches"]
    assert len(matches) == 3
    third = matches[-1]
    # 3번: 필수 docker 1/4 × 70 = 17.5, 우대 0/2, 경력 4년은 1~3년 밖
    assert third["posting_id"] == posting_ids["posting_3_needs_review"]
    assert third["score"] == pytest.approx(17.5)

    assert len(client.get(f"/profiles/{profile_id}/matches", params={"limit": 1}).json()["matches"]) == 1


def test_profile_without_skills_gets_only_career_points(client: TestClient, posting_ids: dict[str, int]) -> None:
    profile_id = create_profile(client, {"name": "기술 없음", "career_years": 5, "skills": []})

    matches = client.get(f"/profiles/{profile_id}/matches").json()["matches"]
    assert {m["score"] for m in matches} == {10.0}
    assert all(m["matched_skills"] == [] for m in matches)


NO_REQUIRED_SKILL_POSTING = """회사명: 예시상사
포지션: 기술 영업 담당자
근무지: 부산
경력: 2~5년

[자격요건]
- 고객사 영업 경험

[우대사항]
- 운전면허 소지
"""


def test_posting_without_required_skills_gets_zero_required_points(client: TestClient) -> None:
    created = client.post("/postings/extract", json={"text": NO_REQUIRED_SKILL_POSTING}).json()
    assert created["status"] == "approved"
    assert created["required_skills"] == [] and created["preferred_skills"] == []
    profile_id = create_profile(client)

    [match] = client.get(f"/profiles/{profile_id}/matches").json()["matches"]

    # 필수 0개 → 0점(만점 아님), 우대 0개 → 20점, 경력 4년은 2~5년 안 → 10점
    assert match["score_detail"] == {"required": 0.0, "preferred": 20.0, "career": 10.0}
    assert match["score"] == pytest.approx(30.0)


def test_missing_profile_returns_404(client: TestClient) -> None:
    for path in ("/profiles/999", "/profiles/999/matches"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


def test_skill_stats_count_only_approved_postings(client: TestClient, posting_ids: dict[str, int]) -> None:
    stats = client.get("/stats/skills", params={"limit": 3}).json()

    # python: 1·2번 모두 필수 / aws: 1·2번 모두 우대 → 둘 다 2건, 필수 건수가 많은 python이 먼저
    assert [row["skill"] for row in stats[:2]] == ["python", "aws"]
    assert stats[0] == {"skill": "python", "posting_count": 2, "required_count": 2, "preferred_count": 0}
    assert stats[1] == {"skill": "aws", "posting_count": 2, "required_count": 0, "preferred_count": 2}
    assert len(stats) == 3

    all_skills = {row["skill"] for row in client.get("/stats/skills", params={"limit": 100}).json()}
    assert "react" not in all_skills  # needs_review 공고의 기술은 세지 않는다
