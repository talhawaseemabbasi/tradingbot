"""Run the read-only monitoring API: ``python -m trademind.api`` (binds 127.0.0.1 by default)."""

from __future__ import annotations

import logging
import os

import uvicorn

from trademind.api.app import ApiSettings, create_app
from trademind.redact import install_redaction


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    install_redaction()
    host = os.environ.get("TRADEMIND_API_HOST", "127.0.0.1")
    port = int(os.environ.get("TRADEMIND_API_PORT", "8090"))
    app = create_app(ApiSettings.from_env())
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
