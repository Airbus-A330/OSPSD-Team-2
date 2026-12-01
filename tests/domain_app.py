"""Historical Calendar HTTP/domain harness, NOT a production security composition.

Tests using this module prove provider mapping, validation, errors and telemetry.
Production write protection is tested separately against app.main and app.hosting.
"""

from app.composition import get_event_provider as get_event_provider
from app.main import _create_calendar_app as create_app

app = create_app()
