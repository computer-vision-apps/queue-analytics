"""Start the queue analytics API on loopback."""

import uvicorn

from queue_analytics import logging_setup
from queue_analytics.api.app import create_app
from queue_analytics.settings import Settings


def main() -> None:
    settings = Settings.from_env()
    logging_setup.configure()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning", server_header=False)


if __name__ == "__main__":
    main()
