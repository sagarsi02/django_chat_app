"""
Responsibility:
HTTP views for authentication and chat pages.
This module keeps request/response orchestration only and delegates business logic to utility helpers.
"""

import json
import logging

from asgiref.sync import async_to_sync
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from open_ai_llm.chat_helpers import enqueue_answer_generation
from utility.auth_redis_helper import (
    LOGIN_INVALID_PASSWORD,
    LOGIN_OK,
    LOGIN_USER_NOT_FOUND,
    SIGNUP_OK,
    SIGNUP_USERNAME_EXISTS,
    create_user,
    user_exists,
    validate_login,
)
from utility.chat_redis_helper import (
    append_processing_message,
    get_answer_by_question_id,
    get_user_chat_payload,
    has_pending_processing_message,
    update_answer_by_question_id,
)
from utility.view_http_helper import build_js_redirect_response, get_safe_next_url

logger = logging.getLogger(__name__)


def login_view(request):
    """
    Responsibility:
    Authenticate user using Redis-backed credentials and initialize session state.
    """
    active_user = request.session.get(settings.SESSION_AUTH_KEY)
    logger.info("[Username : %s]: Message ::Login view requested with method: %s", active_user, request.method)
    if active_user:
        if async_to_sync(user_exists)(active_user):
            logger.info("[Username : %s]: Message ::Active session found; redirecting to home", active_user)
            return redirect("home")
        request.session.pop(settings.SESSION_AUTH_KEY, None)
        active_user = None

    next_url = get_safe_next_url(request, username=active_user)

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        log_user = username

        if not username or not password:
            logger.warning("[Username : %s]: Message ::Login validation failed: username/password missing", log_user)
            return render(
                request,
                "auth/login.html",
                {
                    "next": next_url,
                    "error": "Username and password are required",
                },
                status=400,
            )

        try:
            login_status = async_to_sync(validate_login)(username=username, password=password)
        except Exception as exc:
            logger.error("[Username : %s]: Message ::Login failed due to Redis error: %s", log_user, exc, exc_info=True)
            return render(
                request,
                "auth/login.html",
                {
                    "next": next_url,
                    "error": f"Redis error: {exc}",
                },
                status=503,
            )

        if login_status == LOGIN_USER_NOT_FOUND:
            logger.warning("[Username : %s]: Message ::Login rejected: user does not exist", log_user)
            return render(
                request,
                "auth/login.html",
                {
                    "next": next_url,
                    "signup_success": request.GET.get("signup") == "1",
                    "error": "User not found. Please sign up first.",
                },
                status=404,
            )

        if login_status == LOGIN_INVALID_PASSWORD:
            logger.warning("[Username : %s]: Message ::Login rejected: incorrect password", log_user)
            return render(
                request,
                "auth/login.html",
                {
                    "next": next_url,
                    "signup_success": request.GET.get("signup") == "1",
                    "error": "Incorrect password. Please try again.",
                },
                status=401,
            )

        if login_status == LOGIN_OK:
            request.session[settings.SESSION_AUTH_KEY] = username
            logger.info("[Username : %s]: Message ::Login successful; session initialized", log_user)
            username_json = json.dumps(username)
            next_json = json.dumps(next_url)
            return build_js_redirect_response(
                f"localStorage.setItem('chat_username', {username_json}); window.location.href = {next_json};"
            )

    logger.info("[Username : %s]: Message ::Rendering login page", active_user)
    return render(
        request,
        "auth/login.html",
        {
            "next": next_url,
            "signup_success": request.GET.get("signup") == "1",
        },
    )


def signup_view(request):
    """
    Responsibility:
    Register a new user in Redis and initialize session with post-signup redirect flow.
    """
    active_user = request.session.get(settings.SESSION_AUTH_KEY)
    logger.info("[Username : %s]: Message ::Signup view requested with method: %s", active_user, request.method)
    if active_user:
        if async_to_sync(user_exists)(active_user):
            logger.info("[Username : %s]: Message ::Active session found; redirecting to home", active_user)
            return redirect("home")
        request.session.pop(settings.SESSION_AUTH_KEY, None)
        active_user = None

    next_url = get_safe_next_url(request)

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        log_user = username

        if not username or not password:
            logger.warning("[Username : %s]: Message ::Signup validation failed: username/password missing", log_user)
            return render(
                request,
                "auth/signup.html",
                {
                    "next": next_url,
                    "error": "Username and password are required",
                },
                status=400,
            )

        try:
            signup_status = async_to_sync(create_user)(username=username, password=password)
        except Exception as exc:
            logger.error("[Username : %s]: Message ::Signup failed due to Redis error: %s", log_user, exc, exc_info=True)
            return render(
                request,
                "auth/signup.html",
                {
                    "next": next_url,
                    "error": f"Redis error: {exc}",
                },
                status=503,
            )

        if signup_status == SIGNUP_USERNAME_EXISTS:
            logger.warning("[Username : %s]: Message ::Signup rejected: username already exists", log_user)
            return render(
                request,
                "auth/signup.html",
                {
                    "next": next_url,
                    "error": "Username already exists",
                },
                status=400,
            )

        if signup_status == SIGNUP_OK:
            request.session[settings.SESSION_AUTH_KEY] = username
            logger.info("[Username : %s]: Message ::Signup successful; session initialized", log_user)
            username_json = json.dumps(username)
            next_json = json.dumps(next_url)
            logout_to_login_json = json.dumps("/auth/logout/?next=/auth/login/?signup=1")
            return build_js_redirect_response(
                "if (confirm('Signup successful. Do you want to login now?')) {"
                f"localStorage.setItem('chat_username', {username_json});"
                f"window.location.href = {next_json};"
                "} else {"
                "localStorage.removeItem('chat_username');"
                f"window.location.href = {logout_to_login_json};"
                "}"
            )

    logger.info("[Username : %s]: Message ::Rendering signup page", active_user)
    return render(request, "auth/signup.html", {"next": next_url})


def logout_view(request):
    """
    Responsibility:
    Clear session auth state and redirect user to login while cleaning browser auth markers.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    logger.info("[Username : %s]: Message ::Logout requested", log_user)
    next_url = get_safe_next_url(request, default="/auth/login/")
    request.session.pop(settings.SESSION_AUTH_KEY, None)
    logger.info("[Username : %s]: Message ::Session cleared and redirecting to login", log_user)
    next_json = json.dumps(next_url)
    return build_js_redirect_response(
        "localStorage.removeItem('chat_username');"
        "localStorage.setItem('auth_status', 'logged_out');"
        f"window.location.href = {next_json};"
    )


def welcome_api_view(request):
    """
    Responsibility:
    Render landing page.
    """
    logger.info("[Username : %s]: Message ::Rendering home page", request.session.get(settings.SESSION_AUTH_KEY))
    return render(request, "home.html", {"active_page": "home"})


def chat_api_view(request):
    """
    Responsibility:
    Render chat UI with current authenticated user's Redis-backed chat history.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    logger.info("[Username : %s]: Message ::Rendering chat page", log_user)

    try:
        chat_payload = async_to_sync(get_user_chat_payload)(username=username)
    except Exception:
        logger.error(
            "[Username : %s]: Message ::Failed to load chat payload; falling back to empty message list",
            log_user,
            exc_info=True,
        )
        chat_payload = {"message_list": []}

    messages = []
    for item in chat_payload.get("message_list", []):
        messages.append({"role": "user", "text": item["question"]})
        messages.append(
            {
                "role": "ai",
                "text": item["answer"],
                "question_id": item["question_id"],
                "is_processing": str(item["answer"]).strip() == settings.CHAT_PROCESSING_TEXT,
            }
        )

    context = {
        "active_page": "chat",
        "messages": messages,
        "uploaded_pdf_name": request.session.get("uploaded_pdf_name"),
        "chat_poll_interval_ms": settings.CHAT_POLL_INTERVAL_MS,
        "chat_poll_timeout_ms": settings.CHAT_POLL_TIMEOUT_MS,
        "chat_network_timeout_message": settings.CHAT_NETWORK_TIMEOUT_MESSAGE,
    }
    logger.info("[Username : %s]: Message ::Chat page context built with message count: %s", log_user, len(messages))
    return render(request, "chat.html", context)


@require_POST
def send_chat_message_view(request):
    """
    Responsibility:
    Append a new user question in Redis with default processing answer and return JSON payload.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    logger.info("[Username : %s]: Message ::Send-message endpoint called", log_user)
    if not username:
        logger.warning("[Username : %s]: Message ::Send-message denied due to missing session username", log_user)
        return JsonResponse({"error": "Unauthorized"}, status=401)

    question = request.POST.get("question", "").strip()
    if not question:
        logger.warning("[Username : %s]: Message ::Send-message rejected: empty question", log_user)
        return JsonResponse({"error": "Question is required"}, status=400)

    try:
        if async_to_sync(has_pending_processing_message)(username=username):
            logger.warning("[Username : %s]: Message ::Send-message blocked: pending response already exists", log_user)
            return JsonResponse(
                {"error": "Please wait for the current response to complete before sending another message.", "pending": True},
                status=409,
            )
        message = async_to_sync(append_processing_message)(username=username, question=question)
        try:
            task_result = enqueue_answer_generation(username=username, message=message)
            logger.info(
                "[Username : %s]: Message ::LLM task enqueued with id: %s",
                log_user,
                task_result.id,
            )
        except Exception as exc:
            logger.error(
                "[Username : %s]: Message ::Failed to enqueue LLM task: %s",
                log_user,
                exc,
                exc_info=True,
            )
            async_to_sync(update_answer_by_question_id)(
                username=username,
                question_id=message["question_id"],
                answer=settings.CHAT_QUEUE_FAILURE_MESSAGE,
            )
    except Exception as exc:
        logger.error("[Username : %s]: Message ::Send-message failed due to Redis error: %s", log_user, exc, exc_info=True)
        return JsonResponse({"error": f"Redis error: {exc}"}, status=503)

    logger.info("[Username : %s]: Message ::Message appended successfully with question_id: %s", log_user, message["question_id"])
    return JsonResponse({"ok": True, "message": message})


@require_GET
def poll_chat_answer_view(request):
    """
    Responsibility:
    Return latest answer state for a question so UI polling can stop when processing completes.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    logger.info("[Username : %s]: Message ::Poll-answer endpoint called", log_user)
    if not username:
        logger.warning("[Username : %s]: Message ::Poll-answer denied due to missing session username", log_user)
        return JsonResponse({"error": "Unauthorized"}, status=401)

    question_id = request.GET.get("question_id", "").strip()
    if not question_id:
        logger.warning("[Username : %s]: Message ::Poll-answer rejected: question_id missing", log_user)
        return JsonResponse({"error": "question_id is required"}, status=400)

    try:
        result = async_to_sync(get_answer_by_question_id)(username=username, question_id=question_id)
    except Exception as exc:
        logger.error("[Username : %s]: Message ::Poll-answer failed due to Redis error: %s", log_user, exc, exc_info=True)
        return JsonResponse({"error": f"Redis error: {exc}"}, status=503)

    logger.info(
        "[Username : %s]: Message ::Poll-answer response prepared for question_id: %s, found: %s, processing: %s",
        log_user,
        question_id,
        result.get("found"),
        result.get("is_processing"),
    )
    return JsonResponse(result)


@require_POST
def mark_chat_timeout_view(request):
    """
    Responsibility:
    Mark a processing message as timeout/network issue and persist it in Redis.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    if not username:
        logger.warning("[Username : %s]: Message ::Mark-timeout denied due to missing session username", log_user)
        return JsonResponse({"error": "Unauthorized"}, status=401)

    question_id = request.POST.get("question_id", "").strip()
    if not question_id:
        logger.warning("[Username : %s]: Message ::Mark-timeout rejected: question_id missing", log_user)
        return JsonResponse({"error": "question_id is required"}, status=400)

    updated = async_to_sync(update_answer_by_question_id)(
        username=username,
        question_id=question_id,
        answer=settings.CHAT_NETWORK_TIMEOUT_MESSAGE,
    )
    if not updated:
        logger.warning("[Username : %s]: Message ::Mark-timeout skipped: question id not found: %s", log_user, question_id)
        return JsonResponse({"ok": False, "updated": False}, status=404)

    logger.info("[Username : %s]: Message ::Marked timeout message for question_id: %s", log_user, question_id)
    return JsonResponse({"ok": True, "updated": True, "answer": settings.CHAT_NETWORK_TIMEOUT_MESSAGE})


def pdf_chat_api_view(request):
    """
    Responsibility:
    Handle PDF selection and store uploaded filename in session for chat context rendering.
    """
    username = request.session.get(settings.SESSION_AUTH_KEY)
    log_user = username
    logger.info("[Username : %s]: Message ::PDF chat view requested with method: %s", log_user, request.method)
    if request.method == "POST":
        uploaded_file = request.FILES.get("pdf_file")
        if uploaded_file:
            request.session["uploaded_pdf_name"] = uploaded_file.name
            logger.info("[Username : %s]: Message ::PDF upload received: %s", log_user, uploaded_file.name)
            return redirect("chat")

    logger.info("[Username : %s]: Message ::Rendering PDF chat page", log_user)
    return render(request, "pdf_chat.html", {"active_page": "pdf_chat"})
