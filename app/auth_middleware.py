from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect
from utility.auth_redis_helper import user_exists_sync


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self._handle_request(request)
        if response is not None:
            return response

        return self.get_response(request)

    def _handle_request(self, request):
        path = request.path

        if (
            path.startswith("/static/")
            or path.startswith("/auth/login/")
            or path.startswith("/auth/signup/")
            or path == "/favicon.ico"
        ):
            return None

        session_user = request.session.get(settings.SESSION_AUTH_KEY)
        if session_user:
            if user_exists_sync(session_user):
                return None
            request.session.pop(settings.SESSION_AUTH_KEY, None)

        query = urlencode({"next": request.get_full_path()})
        return redirect(f"/auth/login/?{query}")
