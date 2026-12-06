from pathlib import Path

from app.schemas import ExtractionResult

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def read_sample(name: str) -> str:
    return (SAMPLES_DIR / name).read_text(encoding="utf-8")


def post_sample(client, name: str):
    """samples/의 공고를 POST /postings/extract로 보낸다."""
    return client.post("/postings/extract", json={"text": read_sample(name)})


def make_result(**overrides) -> ExtractionResult:
    data = {
        "company_name": "테스트회사",
        "title": "백엔드 개발자",
        "location": "서울",
        "career_min_years": 0,
        "career_max_years": None,
        "required_skills": [],
        "preferred_skills": [],
        "summary": ["첫째", "둘째", "셋째"],
    }
    data.update(overrides)
    return ExtractionResult.model_validate(data)
