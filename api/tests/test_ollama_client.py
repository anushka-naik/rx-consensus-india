"""Streaming, serial inference, deadlines, and failure recovery."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from pipeline import ollama_client as client


class Response:
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    def raise_for_status(self):
        pass

    def iter_lines(self):
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield json.dumps(chunk).encode()

    def close(self):
        self.closed = True


def chunk(text, done=False, reason='stop'):
    return {"message": {"content": text}, "done": done, "done_reason": reason}


def test_stream_is_assembled_and_progress_is_emitted(monkeypatch):
    calls = []
    response = Response([chunk('{"name":'), chunk('"Test"}'), chunk('', True)])
    def post(url, **kwargs):
        calls.append(kwargs)
        return response
    monkeypatch.setattr(client.requests, 'post', post)
    messages = []
    with client.progress_updates(messages.append):
        result = client.chat({"model": "medgemma", "messages": []})
    assert result['message']['content'] == '{"name":"Test"}'
    assert calls[0]['json']['stream'] is True
    assert calls[0]['stream'] is True
    assert calls[0]['timeout'] == (5.0, 300.0)
    assert calls[0]['json']['options']['num_predict'] == 2048
    assert any('Waiting' in m for m in messages)
    assert any('generating' in m for m in messages)
    assert response.closed


@pytest.mark.parametrize('chunks, message', [
    ([chunk('partial')], 'ended before completion'),
    ([chunk('partial', True, 'length')], 'output limit'),
    ([{"error": "model failed"}], 'model failed'),
    ([requests.ConnectionError('read timed out')], 'connection to Ollama stopped'),
])
def test_failed_streams_are_not_accepted_and_release_slot(monkeypatch, chunks, message):
    response = Response(chunks)
    monkeypatch.setattr(client.requests, 'post', lambda *a, **kw: response)
    with pytest.raises(requests.RequestException, match=message):
        client.chat({"messages": []})
    assert response.closed
    assert client._MODEL_SLOT.acquire(blocking=False)
    client._MODEL_SLOT.release()


def test_timeout_has_actionable_message_and_releases_slot(monkeypatch):
    def fail(*a, **kw):
        raise requests.ReadTimeout('read timeout')
    monkeypatch.setattr(client.requests, 'post', fail)
    with pytest.raises(requests.Timeout, match='smaller crop'):
        client.chat({"messages": []})
    assert client._MODEL_SLOT.acquire(blocking=False)
    client._MODEL_SLOT.release()


def test_active_stream_has_total_deadline(monkeypatch):
    monkeypatch.setattr(client.requests, 'post', lambda *a, **kw: Response([chunk('still generating')]))
    clock = iter([0, 601])
    monkeypatch.setattr(client.time, 'monotonic', lambda: next(clock))
    with pytest.raises(requests.Timeout, match='time allowance'):
        client.chat({"messages": []})


def test_competing_requests_wait_outside_the_http_request(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    second_queued = threading.Event()
    calls = []

    class SlowResponse(Response):
        def iter_lines(self):
            entered.set()
            assert release.wait(3)
            yield from super().iter_lines()

    def post(*args, **kwargs):
        calls.append(kwargs)
        return SlowResponse([chunk('first', True)]) if len(calls) == 1 else Response([chunk('second', True)])

    monkeypatch.setattr(client.requests, 'post', post)
    def second():
        with client.progress_updates(lambda m: second_queued.set() if 'Waiting' in m else None):
            return client.chat({"messages": []})
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.chat, {"messages": []})
        try:
            assert entered.wait(3)
            queued = pool.submit(second)
            assert second_queued.wait(3)
            assert len(calls) == 1  # second request has not started its HTTP timeout
        finally:
            release.set()
        assert first.result()['message']['content'] == 'first'
        assert queued.result()['message']['content'] == 'second'


def test_repetition_retries_once_with_different_sampling_and_discards_partial(monkeypatch):
    calls = []
    aborted = Response([chunk('BAD PARTIAL'), {'error': 'prediction aborted, token repeat limit reached'}])
    recovered = Response([chunk('Stable reading', True)])
    def post(*args, **kwargs):
        calls.append(kwargs)
        return aborted if len(calls) == 1 else recovered
    monkeypatch.setattr(client.requests, 'post', post)
    progress = []
    with client.progress_updates(progress.append), client.inference_trace() as trace:
        result = client.chat({'model': 'medgemma', 'messages': []})
    assert result['message']['content'] == 'Stable reading'
    assert len(calls) == 2
    assert calls[0]['json']['options']['temperature'] == 0
    assert calls[1]['json']['options']['temperature'] == .2
    assert calls[1]['json']['options']['repeat_penalty'] == 1.15
    assert [a['outcome'] for a in trace] == ['repetition_abort', 'complete']
    assert any('retrying once' in detail for detail in progress)
    assert aborted.closed and recovered.closed


def test_repeated_failure_is_explicit_abstention_with_partial_diagnostics(monkeypatch):
    calls = []
    def post(*args, **kwargs):
        calls.append(kwargs)
        return Response([chunk('Unverified text'), {'error': 'prediction aborted, token repeat limit reached'}])
    monkeypatch.setattr(client.requests, 'post', post)
    with pytest.raises(client.RepetitionError) as failure:
        client.chat({'messages': []})
    assert len(calls) == 2
    assert failure.value.error_code == 'model_repetition'
    assert failure.value.partial_output == 'Unverified text'
    assert [a['outcome'] for a in failure.value.inference] == ['repetition_abort', 'repetition_abort']
    assert 'unavailable' in str(failure.value)
    assert client._MODEL_SLOT.acquire(blocking=False)
    client._MODEL_SLOT.release()


def test_http_500_repetition_error_also_recovers(monkeypatch):
    class ServerError(Response):
        status_code = 500
        def json(self):
            return {'error': 'prediction aborted, token repeat limit reached'}
    responses = iter([ServerError([]), Response([chunk('Recovered', True)])])
    monkeypatch.setattr(client.requests, 'post', lambda *a, **kw: next(responses))
    result = client.chat({'messages': []})
    assert result['message']['content'] == 'Recovered'
    assert len(result['inference']) == 2


def test_recovery_shares_original_deadline(monkeypatch):
    responses = []
    def post(*a, **kw):
        responses.append(kw)
        return Response([{'error': 'prediction aborted, token repeat limit reached'}])
    monkeypatch.setattr(client.requests, 'post', post)
    clock = iter([0, 0, 599, 601])
    monkeypatch.setattr(client.time, 'monotonic', lambda: next(clock))
    with pytest.raises(requests.Timeout):
        client.chat({'messages': []})
    assert len(responses) == 1  # no second HTTP call after the overall budget expires


def test_output_limit_is_unavailable_without_repetition_retry(monkeypatch):
    calls = []
    def post(*a, **kw):
        calls.append(kw)
        return Response([chunk('incomplete text', True, 'length')])
    monkeypatch.setattr(client.requests, 'post', post)
    with pytest.raises(client.IncompleteReadingError) as failure:
        client.chat({'messages': []})
    assert len(calls) == 1
    assert failure.value.error_code == 'model_incomplete'
    assert failure.value.partial_output == 'incomplete text'
    assert failure.value.inference[0]['outcome'] == 'incomplete'


def test_plain_word_and_phrase_loops_are_detected_across_scripts():
    assert client.repetitive_tail('Some text. ' + 'वण, ' * 40)
    assert client.repetitive_tail('Uncertain line. ' + 'अस्पष्ट शब्द ' * 20)
    assert client.repetitive_tail('abc' * 40)
    assert not client.repetitive_tail('Patient age 34. Dose 500 mg. BP 120/80. Follow up in 5 days.')
    assert not client.repetitive_tail('राम ' * 5)


def test_stream_word_loop_stops_early_instead_of_consuming_token_budget(monkeypatch):
    calls = []
    def post(*a, **kw):
        response = Response([chunk('वण, ')] * 150 + [chunk('', True)])
        calls.append(response)
        return response
    monkeypatch.setattr(client.requests, 'post', post)
    with pytest.raises(client.RepetitionError) as failure:
        client.chat({'messages': []})
    assert len(calls) == 2
    assert len(failure.value.partial_output) < 250
    assert all(response.closed for response in calls)


def test_json_structure_repetition_is_not_mistaken_for_a_text_loop(monkeypatch):
    text = '[null, ' + 'null, ' * 50 + 'null]'
    monkeypatch.setattr(client.requests, 'post', lambda *a, **kw: Response([chunk(text, True)]))
    result = client.chat({'messages': [], 'format': 'json'})
    assert result['message']['content'] == text
    assert len(result['inference']) == 1
