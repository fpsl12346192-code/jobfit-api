from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Skill


def get_or_create_skills(db: Session, names: Iterable[str]) -> dict[str, Skill]:
    """이름(이미 정규화된 소문자)으로 기술을 한 번에 찾고, 없는 것만 새로 만든다."""
    unique_names = list(dict.fromkeys(names))
    if not unique_names:
        return {}
    skills = {skill.name: skill for skill in db.scalars(select(Skill).where(Skill.name.in_(unique_names)))}
    for name in unique_names:
        if name not in skills:
            skill = Skill(name=name)
            db.add(skill)
            skills[name] = skill
    db.flush()
    return skills
