"""
Responsibility:
Own all chat-message persistence and lookup operations in Redis.
Views should consume simple helper functions and stay orchestration-focused.
"""

import json
import logging
import time
from uuid import uuid4

import redis
from redis.exceptions import ResponseError
from django_chat_app import settings

from utility.redis_connection import redis_client

logger = logging.getLogger(__name__)


def _sanitize_message_list(payload):
    """
    Responsibility:
    Validate and normalize raw chat payload into a safe message_list structure.
    """
    if not isinstance(payload, dict):
        return []

    message_list = payload.get("message_list")
    if not isinstance(message_list, list):
        return []

    cleaned = []
    for item in message_list:
        if not isinstance(item, dict):
            continue

        question_id = str(item.get("question_id") or "").strip()
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if not question_id or not question:
            continue

        cleaned.append(
            {
                "question_id": question_id,
                "question": question,
                "answer": answer or settings.CHAT_PROCESSING_TEXT,
                "created_at": item.get("created_at"),
            }
        )

    return cleaned


async def _read_user_chat_payload(rds, username):
    """
    Responsibility:
    Read per-user chat payload from Redis, supporting hash-field and legacy key formats.
    """
    log_user = username
    logger.info(
        "[Username : %s] : Message :: Reading chat payload from Redis key: %s",
        log_user,
        settings.REDIS_MESSAGE_DATA_KEY,
    )
    raw_user_payload = None
    try:
        raw_user_payload = await rds.hget(settings.REDIS_MESSAGE_DATA_KEY, username)
    except ResponseError:
        # Key might be from older string-based schema; handle below via GET fallback.
        raw_user_payload = None
    if raw_user_payload:
        try:
            parsed = json.loads(raw_user_payload)
        except json.JSONDecodeError:
            logger.warning(
                "[Username : %s] : Message :: Corrupted per-user chat payload JSON detected; returning empty payload",
                log_user,
            )
            return {"message_list": []}
        logger.info("[Username : %s] : Message :: Loaded chat payload from Redis hash field", log_user)
        return {"message_list": _sanitize_message_list(parsed)}

    raw_payload = None
    try:
        key_type = await rds.type(settings.REDIS_MESSAGE_DATA_KEY)
    except Exception:
        key_type = None

    if key_type in ("string", b"string"):
        raw_payload = await rds.get(settings.REDIS_MESSAGE_DATA_KEY)
    if not raw_payload:
        return {"message_list": []}

    try:
        parsed = json.loads(raw_payload)
    except json.JSONDecodeError:
        logger.warning(
            "[Username : %s] : Message :: Corrupted legacy chat payload JSON detected; returning empty payload",
            log_user,
        )
        return {"message_list": []}

    if not isinstance(parsed, dict):
        logger.warning(
            "[Username : %s] : Message :: Legacy chat payload is not a dictionary; returning empty payload",
            log_user,
        )
        return {"message_list": []}

    user_payload = parsed.get(username)
    return {"message_list": _sanitize_message_list(user_payload)}


async def get_user_chat_payload(username):
    """
    Responsibility:
    Return normalized user chat payload; default empty payload for missing user.
    """
    if not username:
        logger.warning("[Username : %s] : Message :: Chat payload request received without username", None)
        return {"message_list": []}

    async with redis_client(username=username) as rds:
        payload = await _read_user_chat_payload(rds, username)
    logger.info(
        "[Username : %s] : Message :: Returning user chat payload with message count: %s",
        username,
        len(payload.get("message_list", [])),
    )
    return payload


async def append_processing_message(username, question):
    """
    Responsibility:
    Append a new question with default "Processing..." answer for given user.
    Persist back into Redis user field.
    """
    log_user = username
    logger.info("[Username : %s] : Message :: Appending new user question to chat payload", log_user)
    async with redis_client(username=log_user) as rds:
        payload = await _read_user_chat_payload(rds, username)
        message_list = payload.get("message_list", [])

        message = {
            "question_id": str(uuid4()),
            "question": question,
            "answer": settings.CHAT_PROCESSING_TEXT,
            "created_at": int(time.time()),
        }
        message_list.append(message)

        new_payload = {"message_list": message_list}
        await rds.hset(settings.REDIS_MESSAGE_DATA_KEY, username, json.dumps(new_payload))

    logger.info(
        "[Username : %s] : Message :: Question appended with processing placeholder; question_id: %s",
        log_user,
        message["question_id"],
    )
    return message


async def get_answer_by_question_id(username, question_id):
    """
    Responsibility:
    Fetch latest answer state for one question_id from user payload.
    Used by polling endpoint.
    """
    if not username:
        logger.warning("[Username : %s] : Message :: Polling requested without username", None)
        return {"found": False, "answer": "", "is_processing": False}

    payload = await get_user_chat_payload(username)
    for item in payload.get("message_list", []):
        if item.get("question_id") == question_id:
            answer = item.get("answer") or ""
            created_at = item.get("created_at")
            if answer.strip() == settings.CHAT_PROCESSING_TEXT and isinstance(created_at, int):
                elapsed = int(time.time()) - created_at
                if elapsed >= settings.CHAT_PROCESSING_TIMEOUT_SECONDS:
                    await update_answer_by_question_id(
                        username=username,
                        question_id=question_id,
                        answer=settings.CHAT_NETWORK_TIMEOUT_MESSAGE,
                    )
                    return {
                        "found": True,
                        "answer": settings.CHAT_NETWORK_TIMEOUT_MESSAGE,
                        "is_processing": False,
                    }
            return {
                "found": True,
                "answer": answer,
                "is_processing": answer.strip() == settings.CHAT_PROCESSING_TEXT,
            }

    logger.info("[Username : %s] : Message :: Polling miss for question_id: %s", username, question_id)
    return {"found": False, "answer": "", "is_processing": False}


async def has_pending_processing_message(username):
    """
    Responsibility:
    Check whether user has any unanswered chat item where answer is still "Processing...".
    """
    if not username:
        return False

    payload = await get_user_chat_payload(username)
    for item in payload.get("message_list", []):
        if str(item.get("answer") or "").strip() == settings.CHAT_PROCESSING_TEXT:
            return True
    return False


async def update_answer_by_question_id(username, question_id, answer):
    """
    Responsibility:
    Update answer text for a specific question_id in user's Redis chat payload.
    """
    if not username or not question_id:
        return False

    async with redis_client(username=username) as rds:
        payload = await _read_user_chat_payload(rds, username)
        updated = False
        for item in payload.get("message_list", []):
            if item.get("question_id") == question_id:
                item["answer"] = answer
                updated = True
                break
        if updated:
            await rds.hset(settings.REDIS_MESSAGE_DATA_KEY, username, json.dumps(payload))
        return updated


def get_user_chat_payload_sync(username):
    """
    Responsibility:
    Synchronous Redis read helper for background workers.
    """
    if not username:
        return {"message_list": []}

    client = None
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        raw = client.hget(settings.REDIS_MESSAGE_DATA_KEY, username)
        if not raw:
            return {"message_list": []}
        parsed = json.loads(raw)
        return {"message_list": _sanitize_message_list(parsed)}
    except Exception:
        return {"message_list": []}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def update_answer_by_question_id_sync(username, question_id, answer):
    """
    Responsibility:
    Synchronous answer update helper for background workers.
    """
    if not username or not question_id:
        return False

    client = None
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        raw = client.hget(settings.REDIS_MESSAGE_DATA_KEY, username)
        if not raw:
            return False
        parsed = json.loads(raw)
        message_list = _sanitize_message_list(parsed)
        updated = False
        for item in message_list:
            if item.get("question_id") == question_id:
                item["answer"] = answer
                updated = True
                break
        if updated:
            client.hset(
                settings.REDIS_MESSAGE_DATA_KEY,
                username,
                json.dumps({"message_list": message_list}),
            )
        return updated
    except Exception:
        return False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def build_llm_context_messages_sync(username, current_question, limit=10):
    """
    Responsibility:
    Build Redis-backed conversation context for LLM from recent Q/A pairs.
    """
    payload = get_user_chat_payload_sync(username)
    recent_items = payload.get("message_list", [])[-limit:]
    messages = []
    for item in recent_items:
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if question:
            messages.append({"role": "user", "content": question})
        if answer and answer != settings.CHAT_PROCESSING_TEXT:
            messages.append({"role": "assistant", "content": answer})
    messages.append({"role": "user", "content": current_question})
    return messages
