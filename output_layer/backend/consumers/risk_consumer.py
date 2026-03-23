from __future__ import annotations

from common.constants import CHANNEL_OUTPUT_RISK_RADAR
from output_layer.backend.consumers.base_consumer import BaseOutputConsumer


class RiskConsumer(BaseOutputConsumer):
    def __init__(self):
        super().__init__(CHANNEL_OUTPUT_RISK_RADAR)

