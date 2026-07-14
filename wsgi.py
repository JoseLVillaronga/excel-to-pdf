"""
WSGI entry point for Gunicorn.
Usage: gunicorn wsgi:app -b 0.0.0.0:8400 -w 2 --timeout 60
"""
from app import app

if __name__ == "__main__":
    app.run()