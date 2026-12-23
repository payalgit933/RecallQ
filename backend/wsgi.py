"""
WSGI entry point for production servers, for example:

    waitress-serve --listen=0.0.0.0:8000 wsgi:app        (Windows)
    gunicorn --workers 3 --bind 0.0.0.0:8000 wsgi:app     (Linux)

Run from inside the backend/ folder.
"""

from app import create_app

app = create_app()
