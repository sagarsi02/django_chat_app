import logging

from django.apps import AppConfig

from utility.logging_helper import setup_application_logging

logger = logging.getLogger(__name__)


class AppConfig(AppConfig):
    name = 'app'

    def ready(self):
        setup_application_logging()
        logger.info("Application logging initialized successfully")
