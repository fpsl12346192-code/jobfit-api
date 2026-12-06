from app.skill_catalog import find_skills, normalize_skill, skill_mentioned


def test_normalize_skill_lowercases_and_resolves_aliases() -> None:
    assert normalize_skill("Python") == "python"
    assert normalize_skill("파이썬") == "python"
    assert normalize_skill("React.js") == "react"
    assert normalize_skill("  Spring   Boot ") == "spring boot"
    assert normalize_skill("Jenkins") == "jenkins"  # 표에 없는 기술은 소문자로만


def test_skill_mentioned_ignores_case_and_accepts_aliases() -> None:
    text = "파이썬과 KUBERNETES 경험이 있는 분"
    assert skill_mentioned(text, "Python")
    assert skill_mentioned(text, "kubernetes")
    assert not skill_mentioned(text, "Docker")


def test_skill_mentioned_respects_word_boundaries() -> None:
    assert not skill_mentioned("JavaScript 개발자", "Java")
    assert not skill_mentioned("PostgreSQL 경험", "SQL")
    assert skill_mentioned("Python을 다룰 줄 아는 분", "python")


def test_find_skills_prefers_longer_match() -> None:
    assert find_skills("Spring Boot와 자바스크립트, Next.js") == ["spring boot", "javascript", "next.js"]
