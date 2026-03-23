from __future__ import annotations

from dataclasses import dataclass

from common.config import OutputLayerSettings, load_output_layer_settings


@dataclass(frozen=True)
class OutputLayerConfig:
    settings: OutputLayerSettings


def get_output_layer_config() -> OutputLayerConfig:
    return OutputLayerConfig(settings=load_output_layer_settings())

