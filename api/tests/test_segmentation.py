"""Geometry, evidence retention, partial failures, evaluation, and API isolation."""
import numpy as np
import cv2
import pytest
from fastapi.testclient import TestClient

from pipeline import segmentation as seg
from api.main import app
from api import segmentation as routes


def test_lines_merge_neighbors_keep_columns_and_pad_marks():
    boxes = [[10, 10, 45, 30], [55, 11, 95, 31], [230, 10, 290, 30],
             [10, 55, 95, 75], [230, 55, 290, 75]]
    result = seg.line_boxes(boxes, 300, 100)
    assert len(result) == 4
    # Column-major, and padding extends beyond detector's glyph boundaries.
    assert result[0] == [6, 6, 99, 35]
    assert result[1][1] > 40 and result[1][0] < 20
    assert result[2][0] > 200 and result[2][1] < 10
    assert seg.line_boxes([[-10, -5, 20, 15], [2, 4, 2, 10]], 30, 20) == [[0, 0, 23, 18]]


class Reader:
    def __init__(self):
        self.calls = []
    def detect(self, image):
        return [[[10, 70, 10, 30], [10, 70, 50, 70]]], [[]]
    def recognize(self, crop, **kwargs):
        self.calls.append(crop.shape)
        return [(None, 'शब्द text', .9)]


def test_line_reader_preserves_provenance_and_does_not_rerun_detection(monkeypatch):
    reader = Reader()
    monkeypatch.setattr(seg, '_get_reader', lambda: reader)
    page = seg.segment_and_read(np.full((100, 100), 255, np.uint8))
    assert [item['id'] for item in page['lines']] == ['L001', 'L002']
    assert page['text'] == 'शब्द text\nशब्द text'
    assert page['dimensions'] == [100, 100]
    assert all(item['alternatives'][0]['variant'] == 'original' for item in page['lines'])
    assert len(reader.calls) == 2
    reader.detect = lambda _: pytest.fail('A crop retry must not redetect the page')
    page = seg.segment_and_read(np.zeros((100, 100), np.uint8), [0, 0, 30, 20])
    assert len(reader.calls) == 4  # retry uses exactly two variants
    assert page['lines'][0]['bbox'] == [0, 0, 30, 20]


def test_disagreement_is_retained_and_review_required():
    class Uncertain:
        def __init__(self):
            self.results = iter([[(None, 'अ', .4)], [(None, 'ब', .8)]])
        def recognize(self, *a, **kw):
            return next(self.results)
    result = seg.read_line(np.ones((30, 100), np.uint8), [0, 0, 100, 30], Uncertain())
    assert result['text'] == 'ब'
    assert result['needs_review']
    assert [item['text'] for item in result['alternatives']] == ['अ', 'ब']


def test_one_failed_line_does_not_erase_successful_siblings(monkeypatch):
    reader = Reader()
    original = reader.recognize
    def recognize(*a, **kw):
        if reader.calls:
            raise RuntimeError('recognizer failed')
        return original(*a, **kw)
    reader.recognize = recognize
    monkeypatch.setattr(seg, '_get_reader', lambda: reader)
    page = seg.segment_and_read(np.ones((100, 100), np.uint8))
    assert page['lines'][0]['status'] == 'read'
    assert page['lines'][1]['status'] == 'error'
    assert page['text'].endswith('[unreadable:L002]')


def test_empty_detection_and_line_limit(monkeypatch):
    reader = Reader()
    reader.detect = lambda _: ([[]], [[]])
    monkeypatch.setattr(seg, '_get_reader', lambda: reader)
    assert seg.segment_and_read(np.zeros((20, 20), np.uint8))['lines'] == []
    monkeypatch.setattr(seg, 'MAX_LINES', 1)
    reader.detect = Reader().detect
    with pytest.raises(ValueError, match='crop the page'):
        seg.segment_and_read(np.zeros((100, 100), np.uint8))


def test_error_metrics_include_insertions_and_unicode_normalization():
    assert seg.transcript_metrics('a b', 'a b')['wer'] == 0
    assert seg.transcript_metrics('a b c', 'a')['wer'] == 2
    assert seg.transcript_metrics('a', 'a b')['wer'] == .5
    assert seg.transcript_metrics('cafe\u0301  Hindi\n', 'café Hindi')['cer'] == 0
    assert seg.transcript_metrics('वण वण', 'वण')['cer'] > 0
    with pytest.raises(ValueError):
        seg.transcript_metrics('text', ' ')


def encoded_image():
    return cv2.imencode('.png', np.ones((100, 100), np.uint8))[1].tobytes()


@pytest.mark.parametrize('region', ['[]', '[0,0,101,20]', '[false,0,10,20]', '[10,10,0,0]', 'null', 'oops'])
def test_invalid_regions_are_rejected(region):
    with TestClient(app) as client:
        response = client.post('/api/segmentation/read', files={'image': ('page.png', encoded_image())}, data={'region': region})
    assert response.status_code == 400


def test_api_read_retains_coordinates(monkeypatch):
    calls = []
    def read(gray, region, recognizer):
        calls.append((gray.shape, region))
        return {'lines': [], 'dimensions': list(gray.shape)}
    monkeypatch.setattr(routes, 'segment_and_read', read)
    with TestClient(app) as client:
        response = client.post('/api/segmentation/read', files={'image': ('page.png', encoded_image())}, data={'region': '[1,2,30,40]'})
        assert client.post('/api/segmentation/read', files={'image': ('bad.png', b'no image')}).status_code == 400
    assert response.status_code == 200
    assert calls == [((100, 100), [1, 2, 30, 40])]


def test_structured_extraction_uses_only_reviewed_nonempty_lines(monkeypatch):
    calls = []
    monkeypatch.setattr(routes, 'extract_line_fields', lambda lines, template, model: calls.append((lines, template, model)) or {'patient': 'verified'})
    with TestClient(app) as client:
        response = client.post('/api/segmentation/extract', json={'lines': [
            {'id': 'L001', 'text': 'unverified'}, {'id': 'L002', 'text': 'verified', 'reviewed': True},
            {'id': 'L003', 'text': ' ', 'reviewed': True}], 'template': {'patient': None}})
        assert response.status_code == 200
        assert response.json()['source_lines'] == [{'id': 'L002', 'text': 'verified', 'reviewed': True}]
        assert client.post('/api/segmentation/extract', json={'lines': [{'id': 'L001', 'text': 'unverified'}]}).status_code == 400
        assert client.post('/api/segmentation/extract', json={'lines': [{'id': 'L001', 'text': 'verified', 'reviewed': True}], 'template': {'bad': []}}).status_code == 400
    assert calls == [([{'id': 'L002', 'text': 'verified', 'reviewed': True}], {'patient': None}, 'medgemma')]


def test_evaluation_api_requires_reference():
    with TestClient(app) as client:
        assert client.post('/api/segmentation/evaluate', json={'prediction': 'x', 'reference': ''}).status_code == 400
        response = client.post('/api/segmentation/evaluate', json={'prediction': 'a b', 'reference': 'a'})
    assert response.json()['wer'] == 1


def test_latin_recognizer_uses_existing_engine_and_preserves_scores(monkeypatch):
    from pipeline import ocr_baseline
    reader = Reader()
    monkeypatch.setattr(seg, '_get_reader', lambda: reader)
    monkeypatch.setattr(ocr_baseline, 'run_ocr', lambda crop: {
        'text': 'Patient age 34', 'export': {'pages': [{'blocks': [{'lines': [{'words': [
            {'confidence': .95}, {'confidence': .9}]}]}]}]}})
    page = seg.segment_and_read(np.ones((100, 100), np.uint8), recognizer='doctr_latin')
    assert not reader.calls  # Hindi recognition must not be used on Latin crops.
    assert all(line['text'] == 'Patient age 34' and line['engine'] == 'doctr_latin' for line in page['lines'])
    assert page['lines'][0]['confidence'] == .9


def test_unknown_recognizer_is_rejected_before_model_loading():
    with TestClient(app) as client:
        response = client.post('/api/segmentation/read', files={'image': ('page.png', encoded_image())}, data={'recognizer': 'unknown'})
    assert response.status_code == 400


def test_draft_extraction_retains_coordinates_and_withholds_inventions(monkeypatch):
    calls = []
    def extract(lines, template, model):
        calls.append((lines, model))
        return {'Name': 'आरव कल्पित', 'Date': '1999-03-11'}
    monkeypatch.setattr(routes, 'extract_line_fields', extract)
    payload = {'policy': 'draft', 'model': 'qwen', 'template': {'Name': None, 'Date': None},
               'lines': [{'id': 'L1', 'text': 'नाम आरव कल्पित', 'bbox': [0, 0, 80, 20]},
                         {'id': 'L2', 'text': '१५ अगस्त २०२०'}]}
    with TestClient(app) as client:
        response = client.post('/api/segmentation/extract', json=payload)
        result = response.json()
        assert response.status_code == 200
        assert result['policy'] == 'draft' and result['model'] == 'qwen2.5vl:7b'
        assert result['fields'] == {'Name': 'आरव कल्पित', 'Date': None}
        assert result['proposed_fields']['Date'] == '1999-03-11'
        assert result['support'][0]['line_spans'] == [['L1']]
        assert calls[0][0][0]['bbox'] == (0, 0, 80, 20)
        assert calls[0][1] == 'qwen'
        assert client.post('/api/segmentation/extract', json={**payload, 'model': 'cloud'}).status_code == 422
        assert client.post('/api/segmentation/extract', json={**payload, 'lines': payload['lines'] * 2}).status_code == 400


def test_line_extraction_is_text_only_and_document_generic(monkeypatch):
    from pipeline import line_extraction as extraction
    calls = []
    monkeypatch.setattr(extraction, 'chat', lambda payload: calls.append(payload) or {
        'message': {'content': '{"Name": "आरव"}'}})
    assert extraction.extract_line_fields([{'id': 'L1', 'text': 'आरव'}], {'Name': None}, 'qwen') == {'Name': 'आरव'}
    payload = calls[0]
    assert payload['model'] == 'qwen2.5vl:7b'
    assert all('images' not in message for message in payload['messages'])
    assert 'clinical record' not in payload['messages'][0]['content']
    assert 'original language' in payload['messages'][0]['content']
    assert 'L1' in payload['messages'][1]['content']


def test_source_support_preserves_script_and_records_multiline_spans():
    from pipeline.line_extraction import source_support
    fields, support = source_support({'date': '15 अगस्त 2020', 'name': 'आरव कल्पित',
                                     'guess': 'Aahir Kolpat', 'empty': None, 'boolean': True}, [
        {'id': 'L1', 'text': 'नाम आरव'}, {'id': 'L2', 'text': 'कल्पित'},
        {'id': 'L3', 'text': '१५. अगस्त. २०२०.'}])
    assert fields == {'date': '15 अगस्त 2020', 'name': 'आरव कल्पित', 'guess': None, 'empty': None, 'boolean': None}
    assert support[0]['line_spans'] == [['L3']]
    assert support[1]['line_spans'] == [['L1', 'L2']]


def test_invalid_line_model_response_is_not_accepted(monkeypatch):
    from pipeline import line_extraction as extraction
    monkeypatch.setattr(extraction, 'chat', lambda payload: {'message': {'content': '{"wrong": 1}'}})
    with pytest.raises(ValueError, match='template'):
        extraction.extract_line_fields([], {'Name': None}, 'medgemma')


def test_source_support_does_not_match_part_of_a_number():
    from pipeline.line_extraction import source_support
    fields, _ = source_support({'age': 99, 'year': 1999}, [{'id': 'L1', 'text': 'Born १९९९'}])
    assert fields == {'age': None, 'year': 1999}
