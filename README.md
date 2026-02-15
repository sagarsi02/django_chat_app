# Django Chat App (Redis + Celery + OpenAI)

Redis-backed chat app jahan per-user chat history Redis me store hoti hai, aur LLM answer generation Celery worker ke through async hoti hai.

## Tech Stack
- Django 6
- Redis (data store + Celery broker)
- Celery
- OpenAI API
- `uv` (package/environment manager)

## 1. Prerequisites
- Python 3.14 (project me currently isi version ke saath run ho raha hai)
- Redis server (local ya remote)
- OpenAI API key
- macOS/Linux shell (commands zsh/bash compatible)

## 2. Install `uv`
Mac/Linux:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
Verify:
```bash
uv --version
```

## 3. Project Setup (venv + deps)
Repo root me jaake:
```bash
cd /path/to/django_chat_app
uv venv .venv
source .venv/bin/activate
uv sync
```

## 4. Environment Configuration (`.env`)
Project root me `.env` file create/update karo:

```env
# Django
SECRET_KEY=django-insecure-local-dev
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
SESSION_AUTH_KEY=app_auth_username

# Redis
REDIS_URL=redis://redis:redis@127.0.0.1:6379/0
REDIS_USERS_HASH_KEY=#USER_LIST
REDIS_MESSAGE_DATA_KEY=#MESSAGE_DATA

# Chat behavior/messages
CHAT_PROCESSING_TEXT=Processing...
CHAT_NETWORK_TIMEOUT_MESSAGE=Network issue. Please retry.
CHAT_QUEUE_FAILURE_MESSAGE=Failed to queue response generation. Please try again.
CHAT_LLM_FAILURE_MESSAGE=Failed to generate answer. Please try again.
CHAT_LLM_NOT_CONFIGURED_MESSAGE=LLM is not configured yet. Please set OPENAI_API_KEY.

# Timeouts / polling
CHAT_POLL_INTERVAL_MS=2000
CHAT_POLL_TIMEOUT_MS=60000
CHAT_PROCESSING_TIMEOUT_SECONDS=60
LLM_CONTEXT_LIMIT=10

# LLM
MODEL_NAME=gpt-4o-mini
MAX_TOKENS=200
TEMPERATURE=0.3
OPENAI_API_KEY=YOUR_OPENAI_API_KEY
```

Important:
- `REDIS_URL` ka username/password valid hone chahiye.
- Redis ACL enabled ho to user ko required permissions do (`GET/SET/HGET/HSET/DEL`, Celery ke queue keys/channels).
- Agar Celery Redis ACL me pub/sub permission issue aaye, worker command me `--without-mingle --without-gossip --without-heartbeat` use karo (recommended below).

## 5. Run Redis
Agar local Redis install hai:
```bash
redis-server
```

Agar Docker use karna hai:
```bash
docker run --name chat-redis -p 6379:6379 -e REDIS_PASSWORD=redis redis:7 redis-server --requirepass redis
```
Then `REDIS_URL` ko accordingly set rakho.

## 6. Run Django
Naya terminal:
```bash
cd /path/to/django_chat_app
source .venv/bin/activate
python manage.py migrate
python manage.py runserver
```
App: `http://127.0.0.1:8000/`

## 7. Run Celery Worker
Dusra terminal:
```bash
cd /path/to/django_chat_app
source .venv/bin/activate
celery -A django_chat_app worker -l info --pool=solo --without-mingle --without-gossip --without-heartbeat
```

## 8. End-to-End Flow
1. User signup/login karta hai (auth state session + localStorage username).
2. Chat message send hote hi Redis me immediately append hota hai with:
   - `question_id`
   - `question`
   - `answer = Processing...`
3. Django Celery task enqueue karta hai.
4. Celery worker OpenAI se answer generate karta hai.
5. Worker Redis me same `question_id` ka `answer` update karta hai.
6. Frontend poll endpoint ko hit karta rehta hai jab tak final answer na aaye.
7. Timeout hone par network issue message show hota hai.

## 9. Project Structure (high-level)
- `app/views.py`: HTTP endpoints + orchestration
- `utility/chat_redis_helper.py`: chat payload read/write/update in Redis
- `utility/auth_redis_helper.py`: auth/user operations in Redis
- `open_ai_llm/chat_helpers.py`: Celery task + OpenAI call
- `templates/chat.html`: chat UI + polling logic
- `django_chat_app/settings.py`: central config + `.env` loading

## 10. Troubleshooting

### Celery task enqueue ho raha hai but execute nahi ho raha
- Worker running check karo.
- Task registration check karo worker logs me.
- `celery -A django_chat_app inspect registered` run karo (ACL restrictions ho to skip).

### Redis ACL `NoPermissionError`
Symptoms:
- `this user has no permissions to access one of the channels used as arguments`

Fix:
- Redis user ko command/channel permissions do.
- Ya worker recommended flags ke saath run karo:
  `--without-mingle --without-gossip --without-heartbeat`

### `WRONGTYPE Operation against a key`
- `REDIS_MESSAGE_DATA_KEY` par old incompatible data type ho sakta hai.
- Redis key clean karke app ko fresh payload likhne do.

### CSRF 403 on send-message
- Browser cookies enabled hon.
- Same host/port se app use karo (`127.0.0.1:8000`).
- Template me CSRF token present hona chahiye.

## 11. Dev Notes
- Config, timeout, and user-facing messages centralized in `settings.py` and `.env`.
- Secrets hardcode mat karo; `.env` use karo.
- Celery result backend intentionally disabled hai (`CELERY_TASK_IGNORE_RESULT=True`) to avoid unnecessary Redis publish issues.
