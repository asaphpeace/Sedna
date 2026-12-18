"""Bring an existing VMS Support path up to date (December 2026).

seed_vms_support.py only adds tiers that are missing, so databases seeded
earlier keep the old lesson text. This script:

  1. rewrites four Practitioner lessons to match today's support process
     (Jira/DSD mechanics, Escalation: who to call, SLA & response times,
     Common Jira/DSD workflows), taking the text from seed_vms_support.py;
  2. replaces three outdated Practitioner quiz questions in place, keeping
     their option rows so earlier quiz attempts still resolve;
  3. adds the new Onboarding tier (13 lessons and a quiz) via the seed;
  4. puts Onboarding first and keeps the other tiers in their order.

Safe to re-run: every step checks before it changes anything.

    docker compose exec backend python -m app.update_vms_support_2026_12
"""
import asyncio

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import AsyncSessionLocal, engine
from app.models import LearningRole, Module, QuizQuestion, Tier
from app.seed_vms_support import PRACTITIONER_MODULES, PRACTITIONER_QUIZ, ROLE_DATA, seed

UPDATED_LESSONS = [
    "Jira/DSD mechanics",
    "Escalation: who to call",
    "SLA & response times",
    "Common Jira/DSD workflows",
]

# Old question text -> new question text (the new wording lives in PRACTITIONER_QUIZ)
REPLACED_QUESTIONS = {
    "Which two fields are explicitly NOT updated by L1 during triage?":
        "A ticket needs an answer from a developer. What does support do?",
    "Why is the SLA & response times module currently just a placeholder?":
        "What does the Dataloy SLA commit to?",
    "What version threshold defines a 'small' upgrade eligible for self-service booking?":
        "Who sets the slot for a Test upgrade, and when is it normally?",
}


async def update(db):
    role = (await db.execute(
        select(LearningRole).where(LearningRole.name == ROLE_DATA["name"])
    )).scalar_one_or_none()
    if role is None:
        print("No VMS Support path yet; running the seed creates it with the current content.")
        await seed(db)
        return

    tier_ids = [t.id for t in (await db.execute(select(Tier).where(Tier.role_id == role.id))).scalars()]

    # 1. Lessons
    by_title = {m["title"]: m for m in PRACTITIONER_MODULES}
    for title in UPDATED_LESSONS:
        data = by_title[title]
        mod = (await db.execute(
            select(Module).where(Module.tier_id.in_(tier_ids), Module.title == title)
        )).scalar_one_or_none()
        if mod is None:
            print(f"  Lesson '{title}' not found; skipped.")
            continue
        if mod.rich_content == data["rich_content"] and not mod.is_placeholder:
            print(f"  Lesson '{title}' already up to date.")
            continue
        mod.description = data["description"]
        mod.learn_items = data["learn_items"]
        mod.rich_content = data["rich_content"]
        mod.is_placeholder = False
        print(f"  Updated lesson '{title}'.")

    # 2. Quiz questions
    new_q = {q["q"]: q for q in PRACTITIONER_QUIZ}
    module_ids = [m.id for m in (await db.execute(select(Module).where(Module.tier_id.in_(tier_ids)))).scalars()]
    for old_text, new_text in REPLACED_QUESTIONS.items():
        question = (await db.execute(
            select(QuizQuestion).options(selectinload(QuizQuestion.options))
            .where(QuizQuestion.module_id.in_(module_ids), QuizQuestion.question_text == old_text)
        )).scalar_one_or_none()
        if question is None:
            print(f"  Question already replaced or missing: {old_text[:60]}")
            continue
        data = new_q[new_text]
        question.question_text = data["q"]
        question.explanation = data["explanation"]
        if len(question.options) != len(data["options"]):
            print(f"  Option count differs for '{new_text[:60]}'; skipped.")
            continue
        for opt, (text, correct) in zip(sorted(question.options, key=lambda o: o.sort_order), data["options"]):
            opt.text = text
            opt.is_correct = correct
        print(f"  Replaced question: {new_text[:60]}")

    await db.commit()

    # 3. New tier(s): the seed adds any tier that's missing and commits
    await seed(db)

    # 4. Tier order follows ROLE_DATA
    order = {t["label"]: i for i, t in enumerate(ROLE_DATA["tiers"])}
    tiers = (await db.execute(select(Tier).where(Tier.role_id == role.id))).scalars().all()
    for t in tiers:
        if t.label in order and t.sort_order != order[t.label]:
            t.sort_order = order[t.label]
    await db.commit()
    print("✓ VMS Support path is up to date; tier order: " + ", ".join(t["label"] for t in ROLE_DATA["tiers"]))


async def main():
    async with AsyncSessionLocal() as db:
        await update(db)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
