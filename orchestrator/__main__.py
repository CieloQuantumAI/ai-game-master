from __future__ import annotations

import uvicorn

from orchestrator.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "orchestrator.app:app",
        host=settings.orchestrator_host,
        port=settings.orchestrator_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
