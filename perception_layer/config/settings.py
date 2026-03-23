from __future__ import annotations

from dataclasses import dataclass

from common.config import PerceptionLayerSettings, load_perception_layer_settings


@dataclass(frozen=True)
class PerceptionLayerConfig:
    settings: PerceptionLayerSettings


def get_perception_layer_config() -> PerceptionLayerConfig:
    return PerceptionLayerConfig(settings=load_perception_layer_settings())

