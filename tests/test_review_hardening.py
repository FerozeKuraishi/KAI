"""Checks for concrete defects found during the December 2026 source review."""
import json
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient

from kai_verifier.api import create_app
from kai_verifier.config import ServiceConfig
from kai_verifier.adapters.openjml.openjml_adapter import parse_openjml_output

ROOT = Path(__file__).resolve().parents[1]


def sql_request(query):
    request = json.loads((ROOT / 'evaluation/cases/dev_sql_01_tenant_ok.json').read_text())
    request['artifact']['files'][0]['content'] = query
    return request


@pytest.mark.parametrize('query, expected', [
    ("SELECT id FROM orders WHERE tenant_id = :t OR tenant_id = ''", 'VIOLATED'),
    ("SELECT id FROM orders WHERE tenant_id = :t", 'PROVEN'),
    ("WITH orders AS (SELECT id, tenant_id FROM other_orders) SELECT id FROM orders WHERE tenant_id = :t", 'UNSUPPORTED'),
])
def test_sql_domain_and_cte_through_http(query, expected):
    response = TestClient(create_app()).post('/v1/verifications', json=sql_request(query))
    assert response.status_code == 200
    report = response.json()
    assert report['overall_status'] == expected
    assert report['ordinary_test_suite_executed'] is False
    if expected == 'VIOLATED':
        result = report['results'][0]
        assert result['witness_validated'] is True
        assert result['counterexamples'][0]['input']['selected_row']['tenant_id'] == ''


def test_java_missing_target_through_http():
    request = json.loads((ROOT / 'evaluation/cases/dev_oj_01_auth_ok.json').read_text())
    request['artifact']['entrypoint'] = 'Missing.approve'
    request['scope']['entrypoint'] = 'Missing.approve'
    report = TestClient(create_app()).post('/v1/verifications', json=request).json()
    assert report['overall_status'] == 'INCONCLUSIVE'
    assert report['all_requested_properties_proven'] is False


def test_java_parser_requires_unique_target_evidence():
    output = (ROOT / 'evidence/m0/openjml/run-001/01_corrected_lightweight/stdout.txt').read_text()
    assert parse_openjml_output(output, '', 'Authorization.approve')['target_method_validated']
    assert not parse_openjml_output(output, '', 'Missing.approve')['target_method_validated']
    assert not parse_openjml_output(output, '', 'Authorization.approveOther')['target_method_validated']
    overloaded = output + output.replace('approve(int,int,int)', 'approve(long,long,long)')
    assert not parse_openjml_output(overloaded, '', 'Authorization.approve')['target_method_validated']
    assert parse_openjml_output(overloaded, '', 'Authorization.approve(int,int,int)')['target_method_validated']


@pytest.mark.parametrize('raw', [
    '{"artifact": {}, "artifact": {}}',
    '{"options": {"engine": "sql", "engine": "openjml"}}',
    '{"value": NaN}',
    '{"value": Infinity}',
    '{"value": -Infinity}',
    '{"value": 1e999}',
    '{"outer": {"k": 1, "k": 2}}',
])
def test_http_rejects_ambiguous_json(raw):
    response = TestClient(create_app()).post('/v1/verifications', content=raw)
    assert response.status_code == 422
    assert response.json()['error'] == 'invalid_json'


@pytest.mark.parametrize('headers', [[], [(b'content-length', b'1')]])
def test_stream_limit_stops_before_reading_remaining_body(headers):
    app = create_app(config=ServiceConfig(max_request_bytes=8))
    received = 0
    sent = []

    async def receive():
        nonlocal received
        received += 1
        if received > 2:
            raise AssertionError('Application consumed input after crossing its byte limit')
        return {'type': 'http.request', 'body': b'12345', 'more_body': True}

    async def send(message):
        sent.append(message)

    async def invoke():
        await app({
            'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
            'method': 'POST', 'scheme': 'http', 'path': '/v1/verifications',
            'raw_path': b'/v1/verifications', 'query_string': b'',
            'headers': headers, 'server': ('test', 80), 'client': ('test', 1),
        }, receive, send)

    anyio.run(invoke)
    assert received == 2
    assert sent[0]['status'] == 413
