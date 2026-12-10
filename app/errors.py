"""Hosted service errors, including the shared Google Calendar failures."""

from team2_calendar.errors import (
    InvalidInputError,
    NotFoundError as NotFoundError,
    PermissionDeniedError as PermissionDeniedError,
    ProviderFailureError as ProviderFailureError,
    ProviderUnavailableError as ProviderUnavailableError,
    ServiceError as ServiceError,
)


class StorageConflictError(InvalidInputError):
    """A create-only workflow storage path is already occupied.

    The underlying Calendar error model has no conflict member, so this retains
    ``invalid_input`` internally while the composition endpoint exposes the
    shared Storage contract's narrower ``409 conflict`` outcome.
    """

    def __init__(self) -> None:
        super().__init__(
            "Storage path already exists",
            public_message=(
                "Storage path already exists; inspect its metadata and content "
                "before retrying"
            ),
        )
