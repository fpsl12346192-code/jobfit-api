"""POST /postings/extract 등 공고 API 통합 테스트. TEST_DATABASE_URL이 있어야 돈다."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm import get_llm_client
from app.main import app
from app.models import Skill
from tests.helpers import HallucinatingMockClient, post_sample


def test_extract_clean_posting_is_approved(client: TestClient) -> None:
    response = post_sample(client, "posting_1_backend.txt")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "approved"
    assert body["company_name"] == "샘플소프트"
    assert body["required_skills"] == ["django", "fastapi", "postgresql", "python"]
    assert body["preferred_skills"] == ["aws", "docker", "redis"]
    assert len(body["summary"]) == 3
    extraction = body["latest_extraction"]
    assert extraction["model_name"] == "mock-rule-based"
    assert extraction["issues"] == []
    assert extraction["raw_response"]


def test_extract_with_issues_is_needs_review(client: TestClient) -> None:
    body = post_sample(client, "posting_3_needs_review.txt").json()

    assert body["status"] == "needs_review"
    assert body["company_name"] == "(회사명 미확인)"
    assert "docker" in body["required_skills"]
    assert "docker" not in body["preferred_skills"]
    issue_types = {issue["issue_type"] for issue in body["latest_extraction"]["issues"]}
    assert issue_types == {"missing_required_field", "duplicate_skill_type"}


def test_same_text_twice_returns_409(client: TestClient) -> None:
    first = post_sample(client, "posting_1_backend.txt")
    second = post_sample(client, "posting_1_backend.txt")

    assert second.status_code == 409
    error = second.json()["error"]
    assert error["code"] == "conflict"
    assert f"id={first.json()['id']}" in error["message"]


def test_skill_not_in_source_is_needs_review(client: TestClient) -> None:
    # LLM이 원문에 없는 kubernetes를 필수 기술로 지어낸 경우
    app.dependency_overrides[get_llm_client] = HallucinatingMockClient

    body = post_sample(client, "posting_1_backend.txt").json()

    assert body["status"] == "needs_review"
    assert "kubernetes" in body["required_skills"]
    issues = body["latest_extraction"]["issues"]
    assert [(i["issue_type"], i["field_name"]) for i in issues] == [("hallucinated_skill", "required_skills")]
    assert "kubernetes" in issues[0]["detail"].lower()


def test_skills_are_reused(client: TestClient, db_session: Session) -> None:
    post_sample(client, "posting_1_backend.txt")
    post_sample(client, "posting_2_data.txt")  # aws, python이 1번 공고와 겹친다

    for name in ("aws", "python"):
        count = db_session.scalar(select(func.count()).select_from(Skill).where(Skill.name == name))
        assert count == 1


def test_list_get_and_approve(client: TestClient) -> None:
    approved_id = post_sample(client, "posting_1_backend.txt").json()["id"]
    review_id = post_sample(client, "posting_3_needs_review.txt").json()["id"]

    listed = client.get("/postings", params={"status": "needs_review"}).json()
    assert [item["id"] for item in listed] == [review_id]
    assert len(client.get("/postings").json()) == 2

    assert client.get(f"/postings/{approved_id}").json()["status"] == "approved"

    approved = client.patch(f"/postings/{review_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert client.get("/postings", params={"status": "needs_review"}).json() == []


def test_missing_posting_returns_404(client: TestClient) -> None:
    response = client.get("/postings/999")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert client.patch("/postings/999/approve").status_code == 404


def test_blank_text_is_rejected(client: TestClient) -> None:
    response = client.post("/postings/extract", json={"text": "   "})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
