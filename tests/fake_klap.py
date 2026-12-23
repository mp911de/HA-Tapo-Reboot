import hashlib
import json
import secrets

from aiohttp import web
from kasa.transports.klaptransport import KlapEncryptionSession


class FakeKlapPlug:
    def __init__(self, auth_hash: bytes) -> None:
        self.auth_hash = auth_hash
        self.requests: list[dict] = []
        self.paths: list[str] = []
        self.session: KlapEncryptionSession | None = None
        self.seeds: tuple[bytes, bytes] | None = None

    async def handshake1(self, request: web.Request) -> web.Response:
        self.paths.append(request.path)
        local_seed = await request.read()
        remote_seed = secrets.token_bytes(16)
        self.seeds = (local_seed, remote_seed)
        digest = hashlib.sha256(local_seed + remote_seed + self.auth_hash).digest()
        response = web.Response(body=remote_seed + digest)
        response.set_cookie("TP_SESSIONID", "session")
        return response

    async def handshake2(self, request: web.Request) -> web.Response:
        self.paths.append(request.path)
        local_seed, remote_seed = self.seeds
        expected = hashlib.sha256(remote_seed + local_seed + self.auth_hash).digest()
        if await request.read() != expected:
            return web.Response(status=403)
        self.session = KlapEncryptionSession(local_seed, remote_seed, self.auth_hash)
        return web.Response()

    async def app_request(self, request: web.Request) -> web.Response:
        self.paths.append(request.path)
        seq = int(request.query["seq"])
        body = await request.read()
        self.session._seq = seq
        self.session._generate_cipher()
        self.requests.append(json.loads(self.session.decrypt(body)))
        self.session._seq = seq - 1
        payload, _ = self.session.encrypt(json.dumps({"error_code": 0}))
        return web.Response(body=payload)


async def start(auth_hash: bytes) -> FakeKlapPlug:
    fake = FakeKlapPlug(auth_hash)
    app = web.Application()
    app.router.add_post("/app/handshake1", fake.handshake1)
    app.router.add_post("/app/handshake2", fake.handshake2)
    app.router.add_post("/app/request", fake.app_request)
    fake.runner = web.AppRunner(app)
    await fake.runner.setup()
    site = web.TCPSite(fake.runner, "127.0.0.1", 0)
    await site.start()
    fake.port = site._server.sockets[0].getsockname()[1]
    return fake
