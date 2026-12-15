import asyncio
import json

from main import app
from sandbox import SandboxUnavailableError


def test_sandbox_unavailable_is_reported_as_service_unavailable():
    handler = app.exception_handlers[SandboxUnavailableError]

    response = asyncio.run(
        handler(None, SandboxUnavailableError("Docker is required."))
    )

    assert response.status_code == 503
    assert json.loads(response.body) == {"detail": "Docker is required."}
