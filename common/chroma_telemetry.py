"""Local Chroma telemetry shim used to silence optional telemetry errors."""

from __future__ import annotations

from chromadb.config import System
from chromadb.telemetry import Telemetry, TelemetryEvent
from overrides import override


class NoOpChromaTelemetry(Telemetry):
    """Drop all Chroma telemetry events for local development runs."""

    def __init__(self, system: System):
        super().__init__(system)

    @override
    def capture(self, event: TelemetryEvent) -> None:
        """Intentionally ignore telemetry events."""
        return None
