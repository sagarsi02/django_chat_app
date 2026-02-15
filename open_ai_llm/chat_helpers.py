import logging

from celery import shared_task
from openai import OpenAI

from django_chat_app import settings
from utility.chat_redis_helper import (
    build_llm_context_messages_sync,
    update_answer_by_question_id_sync,
)

logger = logging.getLogger(__name__)


def _generate_answer_text(username, question):
    if not settings.OPENAI_API_KEY or settings.OPENAI_API_KEY == "OPENAI_API_KEY":
        return settings.CHAT_LLM_NOT_CONFIGURED_MESSAGE

    client = OpenAI(api_key=settings.OPENAI_API_KEY)
    context_messages = build_llm_context_messages_sync(
        username=username,
        current_question=question,
        limit=settings.LLM_CONTEXT_LIMIT,
    )
    response = client.chat.completions.create(
        model=settings.MODEL_NAME,
        max_tokens=settings.MAX_TOKENS,
        messages=context_messages,
        temperature=settings.TEMPERATURE,
    )
    return response.choices[0].message.content or ""


def enqueue_answer_generation(username, message):
    """
    Responsibility:
    Enqueue async LLM answer generation task.
    """
    return get_answer_from_question_from_llm.delay(username=username, message=message)


@shared_task
def get_answer_from_question_from_llm(username, message):
    """
    Responsibility:
    Generate answer from LLM and persist answer update via Redis helper.
    """
    question_id = str((message or {}).get("question_id") or "").strip()
    question = str((message or {}).get("question") or "").strip()
    if not username or not question_id or not question:
        logger.warning(
            "[Username : %s]: Message :: Skipping LLM task due to invalid payload",
            username,
        )
        return

    try:
        answer_text = _generate_answer_text(username=username, question=question)
    except Exception as exc:
        logger.error(
            "[Username : %s]: Message :: LLM generation failed for question_id %s: %s",
            username,
            question_id,
            exc,
            exc_info=True,
        )
        answer_text = settings.CHAT_LLM_FAILURE_MESSAGE

    updated = update_answer_by_question_id_sync(
        username=username,
        question_id=question_id,
        answer=answer_text,
    )
    if updated:
        logger.info(
            "[Username : %s]: Message :: LLM answer saved for question_id: %s",
            username,
            question_id,
        )
    else:
        logger.warning(
            "[Username : %s]: Message :: Question id not found while saving LLM answer: %s",
            username,
            question_id,
        )
