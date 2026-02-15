"""
Responsibility:
Encapsulate authentication-related Redis reads/writes.
Views should call these helpers instead of using Redis directly.
"""
import logging
import redis

from django_chat_app import settings

from utility.redis_connection import redis_client

logger = logging.getLogger(__name__)


LOGIN_OK = "ok"
LOGIN_USER_NOT_FOUND = "user_not_found"
LOGIN_INVALID_PASSWORD = "invalid_password"

SIGNUP_OK = "ok"
SIGNUP_USERNAME_EXISTS = "username_exists"


async def validate_login(username, password):
    """
    Responsibility:
    Validate login credentials against Redis user hash.
    Return one of LOGIN_* constants.
    """
    log_user = username
    logger.info("[Username : %s] : Message :: Validating login credentials", log_user)
    async with redis_client(username=log_user) as rds:
        stored_password = await rds.hget(settings.REDIS_USERS_HASH_KEY, username)

    if stored_password is None:
        logger.warning("[Username : %s] : Message :: Login failed: user not found", log_user)
        return LOGIN_USER_NOT_FOUND
    if stored_password != password:
        logger.warning("[Username : %s] : Message :: Login failed: invalid password", log_user)
        return LOGIN_INVALID_PASSWORD
    logger.info("[Username : %s] : Message :: Login credentials validated successfully", log_user)
    return LOGIN_OK


async def create_user(username, password):
    """
    Responsibility:
    Create new user in Redis only if username is available.
    Return one of SIGNUP_* constants.
    """
    log_user = username
    logger.info("[Username : %s] : Message :: Creating user account", log_user)
    async with redis_client(username=log_user) as rds:
        existing = await rds.hget(settings.REDIS_USERS_HASH_KEY, username)
        if existing is not None:
            logger.warning("[Username : %s] : Message :: Signup blocked: username already exists", log_user)
            return SIGNUP_USERNAME_EXISTS
        await rds.hset(settings.REDIS_USERS_HASH_KEY, username, password)

    logger.info("[Username : %s] : Message :: User account created in Redis user hash", log_user)
    return SIGNUP_OK


async def user_exists(username):
    """
    Responsibility:
    Check whether the username exists in Redis user hash (async path).
    """
    if not username:
        return False
    async with redis_client(username=username) as rds:
        existing = await rds.hget(settings.REDIS_USERS_HASH_KEY, username)
    return existing is not None


def user_exists_sync(username):
    """
    Responsibility:
    Check whether the username exists in Redis user hash (sync path).
    """
    if not username:
        return False
    client = None
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        existing = client.hget(settings.REDIS_USERS_HASH_KEY, username)
        return existing is not None
    except Exception:
        return False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
