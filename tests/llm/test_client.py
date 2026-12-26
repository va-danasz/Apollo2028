"""The LLM client, against a small HTTP server started by the test. No real model is used."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from apollo_debrief.config_models import LlmSettings
from apollo_debrief.llm.client import LlmError, OpenAiCompatibleClient
from builders import make_config
from mock_llm import Call, MockLlm


def answer(content="Hello.", finish_reason="stop") -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}


@pytest.fixture
def server():
    """Set .status, .reply (dict or bytes) or .delay; the requests received are in .requests."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            httpd.requests.append((self.path, self.headers, body))
            time.sleep(httpd.delay)
            reply = httpd.reply if isinstance(httpd.reply, bytes) else json.dumps(httpd.reply).encode()
            try:
                self.send_response(httpd.status)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
            except ConnectionError:
                pass  # the client gave up waiting

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.status, httpd.reply, httpd.delay, httpd.requests = 200, answer(), 0, []
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield httpd
    httpd.shutdown()
    thread.join()
    httpd.server_close()


def make_client(server, key=None, slash="", **llm) -> OpenAiCompatibleClient:
    settings = LlmSettings(LLM_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1{slash}", LLM_MODEL="m",
                           LLM_API_KEY=key)
    config = make_config().llm
    return OpenAiCompatibleClient(settings, config.model_copy(update=llm))


@pytest.mark.parametrize("slash", ["", "/"])
def test_request_and_answer(server, slash):
    server.reply = answer("  Alpha did it.\n")
    client = make_client(server, slash=slash, temperature=0.5, max_tokens=50, seed=7)
    assert client.complete("Rules", "Sentence é") == "Alpha did it."
    [(path, headers, body)] = server.requests
    assert path == "/v1/chat/completions"
    assert "Authorization" not in headers
    assert body == {"model": "m", "temperature": 0.5, "max_tokens": 50, "seed": 7, "stream": False,
                    "messages": [{"role": "system", "content": "Rules"}, {"role": "user", "content": "Sentence é"}]}


def test_reasoning_effort_is_sent_only_if_set(server):
    make_client(server, reasoning_effort="none").complete("s", "u")
    make_client(server).complete("s", "u")
    assert server.requests[0][2]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in server.requests[1][2]


def test_seed_of_one_call(server):
    make_client(server, seed=7).complete("s", "u", seed=0)
    assert server.requests[0][2]["seed"] == 0


def test_api_key_is_sent(server):
    make_client(server, key="secret").complete("s", "u")
    assert server.requests[0][1]["Authorization"] == "Bearer secret"


def test_system_proxy_is_not_used(server, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")  # nothing listens there
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert make_client(server).complete("s", "u") == "Hello."


@pytest.mark.parametrize("reply, problem", [
    (b"not json", "unknown format"),
    (b"\xff", "unknown format"),
    ([], "unknown format"),
    ({"choices": []}, "unknown format"),
    ({"choices": [{"message": {}}]}, "unknown format"),
    (answer(" \n"), "empty answer"),
    (answer(None), "empty answer"),
    (answer("Alpha did", "length"), "cut off"),
])
def test_unusable_answers(server, reply, problem):
    server.reply = reply
    with pytest.raises(LlmError, match=problem):
        make_client(server).complete("s", "u")


def test_http_error_does_not_repeat_the_servers_text(server):
    server.status, server.reply = 500, b"prompt was: Team Alpha"
    with pytest.raises(LlmError, match="HTTP 500") as e:
        make_client(server).complete("s", "u")
    assert "Alpha" not in str(e.value)


def test_timeout(server):
    server.delay = 0.3
    with pytest.raises(LlmError, match="did not answer in 0.05 seconds"):
        make_client(server, timeout_seconds=0.05).complete("s", "u")


def test_server_not_running():
    settings = LlmSettings(LLM_BASE_URL="http://127.0.0.1:1/v1", LLM_MODEL="m")
    with pytest.raises(LlmError, match="cannot be reached"):
        OpenAiCompatibleClient(settings, make_config().llm).complete("s", "u")


def test_mock():
    llm = MockLlm("one", LlmError("down"))
    assert llm.complete("s", "u", seed=3) == "one"
    with pytest.raises(LlmError, match="down"):
        llm.complete("s", "u2")
    assert llm.calls == [Call("s", "u", 3), Call("s", "u2", None)]
