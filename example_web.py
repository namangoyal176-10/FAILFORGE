"""Minimal WSGI development services. Run with python example_web.py flask|django."""

import secrets, sys
from pathlib import Path
from wsgiref.simple_server import make_server
from forge_link import SCENARIOS, django_route, mount_flask
from example_checkout import sandbox


def health_data():
    return {"ok": True}


async def ready():
    return health_data()["ok"]


def serve(mode):
    port = {"django": 18995, "flask": 18996}[mode]
    options = dict(
        port=port,
        enabled=SCENARIOS,
        sandbox=sandbox,
        ready=ready,
        repo=Path(__file__).parent,
    )
    if mode == "flask":
        from flask import Flask

        app = Flask(__name__, static_folder=None)

        @app.get("/health")
        def health():
            return health_data()

        mount_flask(app, **options)
    else:
        import django
        from django.conf import settings
        from django.core.wsgi import get_wsgi_application
        from django.urls import path
        from django.http import JsonResponse

        settings.configure(
            SECRET_KEY=secrets.token_urlsafe(),
            ALLOWED_HOSTS=["127.0.0.1"],
            ROOT_URLCONF=__name__,
            DEBUG=False,
        )
        django.setup()
        global urlpatterns
        urlpatterns = [
            path("health", lambda request: JsonResponse(health_data())),
            django_route(**options),
        ]
        app = get_wsgi_application()
    with make_server("127.0.0.1", port, app) as server:
        server.serve_forever()


if __name__ == "__main__":
    serve(sys.argv[1])
