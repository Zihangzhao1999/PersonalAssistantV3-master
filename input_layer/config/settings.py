from __future__ import annotations

from dataclasses import dataclass

from common.config import InputLayerSettings, load_input_layer_settings


@dataclass(frozen=True)
class InputLayerConfig:
    settings: InputLayerSettings


def get_input_layer_config() -> InputLayerConfig:
    return InputLayerConfig(settings=load_input_layer_settings())

