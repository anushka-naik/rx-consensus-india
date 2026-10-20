"""The isolated runtime preserves OCR evidence and reports worker failures."""
import io
import json
import os
from pathlib import Path

import numpy as np
import pytest

from pipeline import ocr_paddle as paddle


class Worker:
    def __init__(self, reply):
        read, write = os.pipe()
        os.write(write, reply.encode())
        os.close(write)
        self.stdout = os.fdopen(read)
        self.stdin = io.StringIO()
    def poll(self):
        return None


def test_installed_isolated_environment_is_used_without_importing_paddle(monkeypatch, tmp_path):
    python = tmp_path / 'python'
    python.touch()
    monkeypatch.setattr(paddle, 'PYTHON', python)
    monkeypatch.setattr(paddle, '_read_with_worker', lambda image: {'text': 'isolated'})
    monkeypatch.setattr(paddle, '_load', lambda: pytest.fail('Do not load Paddle into the main app'))
    assert paddle.run_paddle_ocr(np.ones((4, 4), np.uint8)) == {'text': 'isolated'}


@pytest.mark.parametrize('reply,error', [
    ({'text': 'शब्द', 'regions': [{'text': 'शब्द', 'confidence': .8, 'bbox': [[0, 0], [1, 1]]}]}, None),
    ({'error': 'recognition failed'}, 'recognition failed'),
    (None, 'worker stopped: diagnostic log'),
])
def test_worker_protocol_retains_evidence_and_cleans_temporary_image(monkeypatch, reply, error):
    worker = Worker(json.dumps(reply) + '\n' if reply is not None else '')
    monkeypatch.setattr(paddle, '_worker', worker)
    monkeypatch.setattr(paddle, '_worker_log', io.StringIO('diagnostic log'))
    try:
        if error:
            with pytest.raises(RuntimeError, match=error):
                paddle._read_with_worker(np.ones((4, 4), np.uint8))
        else:
            assert paddle._read_with_worker(np.ones((4, 4), np.uint8)) == reply
        path = json.loads(worker.stdin.getvalue())['image']
        assert not Path(path).exists()
    finally:
        worker.stdout.close()
