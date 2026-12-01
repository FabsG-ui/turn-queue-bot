"""Entry point: python -m turnqueue"""

import logging
import sys

from dotenv import load_dotenv

from .bot import TurnQueueBot
from .config import ConfigError, Settings


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except ConfigError as e:
        sys.exit(f"Configuration error: {e}")
    TurnQueueBot(settings).run(settings.token, log_handler=None)


if __name__ == "__main__":
    main()
