"""App factory for the e2e stack only: the real app, with a FakeGateway as the AI gateway.

Nothing is scripted, so every AI call fails the way a provider outage does: the conversation
falls back to tap-only questions and the report to the template. The run is deterministic and
needs no network. Never used outside docker-compose.e2e.yml.
"""

from app.ai.fake import FakeGateway
from app.main import create_app as _create_app


def create_app():  # type: ignore[no-untyped-def]
    app = _create_app()
    app.state.ai_gateway = FakeGateway()  # install() leaves None; gateway() keeps what is set
    return app
