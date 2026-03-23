from __future__ import annotations

from common.bus import get_bus
from common.models import PerceivedObject
from perception_layer.config.settings import get_perception_layer_config


class PerceivedObjectProducer:
    def __init__(self, stream_name: str | None = None, bus=None):
        settings = get_perception_layer_config().settings
        self.stream_name = stream_name or settings.output_stream
        self.bus = bus or get_bus()

    def publish(self, perceived_object: PerceivedObject) -> int:#将PerceivedObject对象转换为字典，并通过common.bus将其发布到指定的事件流中，返回消息ID
        return self.bus.append(self.stream_name, perceived_object.to_dict())
