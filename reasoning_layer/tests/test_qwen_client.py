from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_qwen_client.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest

from reasoning_layer.llm.qwen_client import QwenClient, QwenClientError


class FakeGenerationAPI:
    def __init__(self, response=None, exception=None):
        self.response = response
        self.exception = exception

    def call(self, **kwargs):
        if self.exception:
            raise self.exception
        return self.response


class FakeObject:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class QwenClientTests(unittest.TestCase):
    def test_qwen_client_returns_text_for_successful_response(self):
        response = FakeObject(
            status_code=200,
            output=FakeObject(
                choices=[
                    FakeObject(
                        message=FakeObject(
                            content="Structured answer from qwen."
                        )
                    )
                ]
            ),
        )
        client = QwenClient(
            api_key="test-key",
            generation_api=FakeGenerationAPI(response=response),
        )
        text = client.chat([{"role": "user", "content": "hello"}])
        self.assertEqual(text, "Structured answer from qwen.")

    def test_qwen_client_handles_status_errors(self):
        response = FakeObject(status_code=401, message="invalid api key", output=FakeObject(choices=[]))
        client = QwenClient(api_key="test-key", generation_api=FakeGenerationAPI(response=response))
        with self.assertRaises(QwenClientError):
            client.chat([{"role": "user", "content": "hello"}])

    def test_qwen_client_handles_empty_or_invalid_payloads(self):
        client = QwenClient(api_key="test-key", generation_api=FakeGenerationAPI(response=None))
        with self.assertRaises(QwenClientError):
            client.chat([{"role": "user", "content": "hello"}])

    def test_qwen_client_surfaces_sdk_failures(self):
        client = QwenClient(api_key="test-key", generation_api=FakeGenerationAPI(exception=TimeoutError("slow")))
        with self.assertRaises(QwenClientError):
            client.chat([{"role": "user", "content": "hello"}])


if __name__ == "__main__":
    unittest.main()
