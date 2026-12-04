"""DZT-15: Düşünmeyi (think/reasoning) provider parametreleriyle kapatma testleri."""
import copy
import unittest
from unittest.mock import patch

from backend.lmstudio_client import LMStudioClient


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text='', lines=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = {}
        self._lines = lines or []
        self.closed = False

    def json(self):
        if self._payload is None:
            raise ValueError('no json payload')
        return self._payload

    def iter_lines(self):
        return iter(self._lines)

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _ok_chat(content='merhaba'):
    return FakeResponse(200, {'choices': [{'message': {'content': content}}]})


class ThinkingDisableTests(unittest.TestCase):
    def setUp(self):
        self.client = LMStudioClient()
        self.client.model = 'test-model'

    def test_build_payload_includes_enable_thinking_false(self):
        payload = self.client._build_chat_payload('soru', 0.7, 0.9, 100, disable_thinking=True)
        self.assertEqual(payload['chat_template_kwargs'], {'enable_thinking': False})

    def test_build_payload_without_disable_has_no_thinking_fields(self):
        payload = self.client._build_chat_payload('soru', 0.7, 0.9, 100, disable_thinking=False)
        self.assertNotIn('chat_template_kwargs', payload)
        self.assertNotIn('reasoning_effort', payload)

    def test_openai_provider_uses_reasoning_effort(self):
        self.client.provider = 'openai'
        payload = self.client._build_chat_payload('soru', 0.7, 0.9, 100, disable_thinking=True)
        self.assertEqual(payload['reasoning_effort'], 'minimal')
        self.assertNotIn('chat_template_kwargs', payload)

    def test_chat_sends_thinking_off_and_retries_without_on_400(self):
        calls = []

        def fake_post(url, headers=None, json=None, timeout=None, stream=False):
            calls.append(copy.deepcopy(json))
            if len(calls) == 1:
                return FakeResponse(400, text='unsupported field chat_template_kwargs')
            return _ok_chat('cevap')

        with patch.object(self.client.session, 'post', side_effect=fake_post):
            reply = self.client.chat([{'role': 'user', 'content': 'selam'}])

        self.assertEqual(reply, 'cevap')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]['chat_template_kwargs'], {'enable_thinking': False})
        self.assertNotIn('chat_template_kwargs', calls[1])

    def test_chat_stream_sends_thinking_off_and_retries_without_on_400(self):
        calls = []
        sse = [
            b'data: {"choices":[{"delta":{"content":"mer"}}]}',
            b'data: {"choices":[{"delta":{"content":"haba"}}]}',
            b'data: [DONE]',
        ]

        def fake_post(url, headers=None, json=None, timeout=None, stream=False):
            calls.append(copy.deepcopy(json))
            if len(calls) == 1:
                return FakeResponse(400, text='enable_thinking is not supported')
            return FakeResponse(200, lines=sse)

        with patch.object(self.client.session, 'post', side_effect=fake_post):
            chunks = list(self.client.chat_stream([{'role': 'user', 'content': 'selam'}]))

        self.assertEqual(''.join(chunks), 'merhaba')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]['chat_template_kwargs'], {'enable_thinking': False})
        self.assertNotIn('chat_template_kwargs', calls[1])

    def test_chat_stream_can_keep_thinking_enabled(self):
        calls = []

        def fake_post(url, headers=None, json=None, timeout=None, stream=False):
            calls.append(copy.deepcopy(json))
            return FakeResponse(200, lines=[b'data: [DONE]'])

        with patch.object(self.client.session, 'post', side_effect=fake_post):
            list(self.client.chat_stream(
                [{'role': 'user', 'content': 'selam'}], disable_thinking=False
            ))

        self.assertNotIn('chat_template_kwargs', calls[0])


if __name__ == '__main__':
    unittest.main()
