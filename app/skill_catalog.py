"""기술 이름 정규화와 원문 검색.

- 표준 이름은 소문자다. DB의 skills.name에는 표준 이름만 저장한다.
- 별칭("파이썬", "React.js")은 표준 이름("python", "react")으로 바꾼다.
- 표에 없는 기술은 소문자·공백 정리만 해서 그대로 쓴다.
"""

import re
from functools import lru_cache

# 표준 이름: 별칭들. 한글 별칭은 다른 단어 안에 섞여 잘못 걸리지 않을 것만 넣는다(예: "뷰"는 "인터뷰"에 걸려서 뺐다).
_SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "python": ("파이썬",),
    "java": ("자바",),
    "javascript": ("js", "자바스크립트"),
    "typescript": ("ts", "타입스크립트"),
    "go": ("golang", "고랭"),
    "kotlin": ("코틀린",),
    "sql": (),
    "fastapi": (),
    "django": ("장고",),
    "flask": ("플라스크",),
    "spring": ("스프링",),
    "spring boot": ("springboot", "스프링 부트"),
    "node.js": ("nodejs", "node"),
    "react": ("react.js", "reactjs", "리액트"),
    "next.js": ("nextjs", "넥스트"),
    "vue": ("vue.js", "vuejs"),
    "postgresql": ("postgres", "포스트그레스"),
    "mysql": (),
    "mongodb": ("mongo", "몽고db", "몽고디비"),
    "redis": ("레디스",),
    "kafka": ("카프카",),
    "airflow": ("에어플로우",),
    "spark": ("스파크",),
    "docker": ("도커",),
    "kubernetes": ("k8s", "쿠버네티스"),
    "aws": ("아마존 웹 서비스",),
    "gcp": ("google cloud", "구글 클라우드"),
    "git": (),
    "linux": ("리눅스",),
    "jest": (),
}


def _key(name: str) -> str:
    """대소문자와 공백 차이를 없앤 비교용 키."""
    return " ".join(name.strip().lower().split())


_ALIAS_TO_CANONICAL: dict[str, str] = {
    _key(alias): canonical
    for canonical, aliases in _SKILL_ALIASES.items()
    for alias in (canonical, *aliases)
}


def normalize_skill(name: str) -> str:
    """기술 이름을 표준 이름(소문자)으로 바꾼다. 표에 없으면 소문자로만 정리한다."""
    key = _key(name)
    return _ALIAS_TO_CANONICAL.get(key, key)


def surface_forms(canonical: str) -> tuple[str, ...]:
    """표준 이름과 그 별칭들."""
    return (canonical, *_SKILL_ALIASES.get(canonical, ()))


@lru_cache(maxsize=None)
def _pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(_key(term)).replace(r"\ ", r"\s*")
    if term.isascii():
        # 영문은 단어 경계를 본다: "java"가 "javascript" 안에서, "sql"이 "postgresql" 안에서 걸리지 않게.
        # 한글 조사가 바로 붙는 경우("Python을")는 영숫자가 아니므로 그대로 걸린다.
        return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def mentions(text: str, term: str) -> bool:
    return _pattern(term).search(text) is not None


def skill_mentioned(text: str, name: str) -> bool:
    """원문에 이 기술이 나오는가. 대소문자 차이와 별칭("파이썬" = "Python")은 같은 것으로 본다."""
    canonical = normalize_skill(name)
    return any(mentions(text, form) for form in (name, *surface_forms(canonical)))


def find_skills(text: str) -> list[str]:
    """원문에 나오는 기술(표에 있는 것만)의 표준 이름을 나온 순서대로 돌려준다.

    겹치는 표기는 긴 쪽을 택한다: "Spring Boot"는 spring이 아니라 spring boot, "자바스크립트"는 javascript.
    """
    matches: list[tuple[int, int, str]] = []
    for canonical in _SKILL_ALIASES:
        for form in surface_forms(canonical):
            for match in _pattern(form).finditer(text):
                matches.append((match.start(), match.end(), canonical))
    matches.sort(key=lambda m: (m[0], -(m[1] - m[0])))

    found: list[str] = []
    last_end = -1
    for start, end, canonical in matches:
        if start < last_end:
            continue
        last_end = end
        if canonical not in found:
            found.append(canonical)
    return found
