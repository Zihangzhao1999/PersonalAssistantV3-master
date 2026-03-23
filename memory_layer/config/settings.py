from __future__ import annotations

from dataclasses import dataclass

from common.config import MemoryLayerSettings, load_memory_layer_settings


@dataclass(frozen=True)
class MemoryLayerConfig:
    settings: MemoryLayerSettings


def get_memory_layer_config() -> MemoryLayerConfig:
    return MemoryLayerConfig(settings=load_memory_layer_settings())

