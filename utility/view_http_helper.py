"""
Responsibility:
Provide request/response helper utilities used by view controllers.
"""
import logging

from django.http import HttpResponse

logger = logging.getLogger(__name__)


def get_safe_next_url(request, username=None, default="/"):
    """
    Responsibility:
    Validate and return in-app next URL; block external redirect values.
    """
    next_url = request.GET.get("next") or request.POST.get("next") or default
    if not str(next_url).startswith("/"):
        logger.warning("[Username : %s]: Message ::Unsafe next URL blocked: %s", username, next_url)
        return default
    logger.info("[Username : %s]: Message ::Resolved safe next URL: %s", username, next_url)
    return next_url


def build_js_redirect_response(script):
    """
    Responsibility:
    Wrap JavaScript redirect/localStorage actions in a minimal HTML response.
    """
    logger.info("[Username : %s]: Message ::Returning JavaScript redirect response", None)
    return HttpResponse(
        f"<!doctype html><html><head><meta charset='utf-8'></head><body><script>{script}</script></body></html>"
    )
