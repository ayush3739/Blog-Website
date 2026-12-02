# Vercel serverless entry point
import os
import sys

# Add parent directory to path so we can import main
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import app as flask_app


class VercelPathMiddleware:
    """Restore original request path if Vercel forwards /api/index(.py) as PATH_INFO."""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path in ("/api/index", "/api/index.py"):
            original = (
                environ.get("HTTP_X_VERCEL_ORIGINAL_PATH")
                or environ.get("HTTP_X_FORWARDED_URI")
                or environ.get("HTTP_X_ORIGINAL_URL")
                or environ.get("HTTP_X_MATCHED_PATH")
                or environ.get("REQUEST_URI")
            )
            if not original:
                print("VercelPathMiddleware environ keys:", {k: v for k, v in environ.items() if isinstance(v, str) and k.startswith("HTTP_")})
            if original:
                if "?" in original:
                    orig_path, orig_qs = original.split("?", 1)
                    if not environ.get("QUERY_STRING"):
                        environ["QUERY_STRING"] = orig_qs
                else:
                    orig_path = original
                if orig_path and orig_path not in ("/api/index", "/api/index.py"):
                    environ["PATH_INFO"] = orig_path
        return self.wsgi_app(environ, start_response)


app = VercelPathMiddleware(flask_app)
application = app
