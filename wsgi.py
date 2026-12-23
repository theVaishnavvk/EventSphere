"""Vercel WSGI entry point. Database connections open only during requests."""

from app import create_app

app = create_app()
