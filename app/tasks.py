"""
Responsibility:
Expose Celery tasks under installed Django app modules so autodiscovery always registers them.
"""

from open_ai_llm.chat_helpers import get_answer_from_question_from_llm

__all__ = ["get_answer_from_question_from_llm"]
