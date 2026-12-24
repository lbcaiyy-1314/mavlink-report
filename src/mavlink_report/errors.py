"""User-facing exceptions."""


class MavlinkReportError(Exception):
    """Base exception for all expected failures."""


class ConfigError(MavlinkReportError):
    """The YAML configuration is invalid."""


class CaptureError(MavlinkReportError):
    """A live or offline capture could not be performed."""


class DataError(MavlinkReportError):
    """A captured file or metadata bundle is invalid."""
