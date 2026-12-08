"""Browser to MQTT adapter. No journal, admin channel or access to a plant broker."""

import asyncio
import json
import secrets
from pathlib import Path

import aiomqtt
from aiohttp import WSMsgType, web

from lab.contract import ARCHIVES, BAIT, CATALOG, CHECK, CONTROL, DESK_PREFIX, SHEETS, TELEMETRY

HERE = Path(__file__).resolve().parent
READ = {"overview": TELEMETRY, "inventory": CATALOG, "archives": ARCHIVES, "order": BAIT,
        "console": CONTROL, **{tag: topic for tag, topic in SHEETS.items()}}
KIND = {topic: kind for kind, topic in READ.items()}
COMMANDS = {"valve_open": {"action": "SET_VALVE", "value": True},
            "valve_close": {"action": "SET_VALVE", "value": False}, "standby": {"action": "SHUTDOWN"}}


class Visit:
    def __init__(self, client, ws):
        self.client, self.ws = client, ws
        self.marker = None

    async def incoming(self):
        async for message in self.client.messages:
            kind = KIND.get(str(message.topic))
            if not kind or kind == "console":
                continue
            data = json.loads(message.payload)
            if kind == "order":
                self.marker = data.pop("marker")
            await self.ws.send_json({"type": kind, "data": data})

    async def clicks(self):
        async for frame in self.ws:
            if frame.type != WSMsgType.TEXT:
                return
            # Text commands are fixed UI intents, never arbitrary topics, payloads or hosts.
            key = frame.data
            if key == "leave":
                return
            if key in READ:
                await self.client.subscribe(READ[key])
            elif key in COMMANDS:
                await self.client.publish(CONTROL, json.dumps(COMMANDS[key]))
                await self.ws.send_json({"type": "notice", "text": "Demande transmise. Vérifier le résultat sur les instruments."})
            elif key == "stamp" and self.marker:
                await self.client.publish(CHECK, self.marker)
                await self.ws.send_json({"type": "notice", "text": "Pointage transmis pour le bon OT-214."})
            else:
                await self.ws.send_json({"type": "notice", "text": "Choix indisponible pour cette visite."})

    async def run(self):
        await self.client.subscribe(TELEMETRY)
        await self.ws.send_json({"type": "online"})
        tasks = [asyncio.create_task(fn()) for fn in (self.incoming, self.clicks)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def visit(request):
    if (request.host.split(":")[0] not in {"localhost", "127.0.0.1"} or
            request.headers.get("Origin") != f"{request.scheme}://{request.host}"):
        raise web.HTTPForbidden()
    ws = web.WebSocketResponse(max_msg_size=128, heartbeat=15)
    await ws.prepare(request)
    try:
        async with aiomqtt.Client("gateway", port=1883, protocol=aiomqtt.ProtocolVersion.V311,
                                   identifier=DESK_PREFIX + secrets.token_hex(4), clean_session=True,
                                   keepalive=20, timeout=5, max_queued_incoming_messages=32) as client:
            await Visit(client, ws).run()
    except (aiomqtt.MqttError, TimeoutError):
        if not ws.closed:
            await ws.send_json({"type": "fault", "text": "Poste occupé ou liaison indisponible. Réessayer dans un instant."})
    finally:
        await ws.close()
    return ws


async def asset(request):
    name = request.match_info.get("name", "index.html")
    return web.FileResponse(HERE / name, headers={
        "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    })


async def health(request):
    return web.Response(text="ok")


def app():
    service = web.Application()
    service.router.add_get("/", asset)
    service.router.add_get("/{name:desk\\.css|desk\\.js}", asset)
    service.router.add_get("/visit", visit)
    service.router.add_get("/healthz", health)
    return service


if __name__ == "__main__":
    web.run_app(app(), port=8502, access_log=None)
