"""The real AAO client against a mocked HTTP transport."""

from __future__ import annotations

import json

import httpx

from src.aao_client import AAOClient, FakeAAOClient
from src.models import Action
from src.services import WidgetService


def make_client(handler) -> AAOClient:
    client = AAOClient("http://aao.test/webapi", 1.0)
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def echo(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    for item in body.get("getvars", []):
        item["value"] = 7
    return httpx.Response(200, json=body)


def writes_fail(request: httpx.Request) -> httpx.Response:
    if "getvars" in json.loads(request.content):
        return echo(request)
    raise httpx.ReadTimeout("timeout")


def polls_fail(request: httpx.Request) -> httpx.Response:
    if "getvars" in json.loads(request.content):
        raise httpx.ReadTimeout("timeout")
    return httpx.Response(200)


async def test_read_many_returns_values_and_sets_healthy():
    client = make_client(echo)
    assert client.healthy is False
    assert await client.read_many(["L:X", "L:X"]) == {"L:X": 7}
    assert client.healthy is True


async def test_failed_write_is_reported_but_keeps_connection_healthy():
    client = make_client(writes_fail)
    await client.read_many(["L:X"])
    assert await client.execute(Action(event="E")) is False
    assert client.healthy is True


async def test_successful_write_does_not_hide_failed_poll():
    client = make_client(polls_fail)
    client._healthy = True
    assert await client.read_many(["L:X"]) == {}
    assert await client.execute(Action(event="E")) is True
    assert client.healthy is False


async def test_failed_single_read_keeps_connection_healthy():
    client = make_client(polls_fail)
    client._healthy = True
    assert await client.read("A:TITLE, String") is None
    assert client.healthy is True


async def test_non_object_response_is_tolerated():
    client = make_client(lambda request: httpx.Response(200, json=[1]))
    assert await client.read_many(["L:X"]) == {}


async def test_press_reports_unconfirmed_action(aircraft):
    service = WidgetService(aircraft, FakeAAOClient(online=False))
    error = await service.press("btn_nostate")
    assert error is not None and error.code == "AAO_WRITE_FAILED"
