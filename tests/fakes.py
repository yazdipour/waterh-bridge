import json

import httpx

from waterh import protocol


class FakeBottle:
    def __init__(self, log_packets: list[bytes]):
        self.log_packets = log_packets
        self.writes: list[bytes] = []
        self.callback = None

    def __call__(self, address):
        self.address = address
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def start_notify(self, char, callback):
        assert char == protocol.NOTIFY_CHAR
        self.callback = callback

    async def write_gatt_char(self, char, data):
        assert char == protocol.WRITE_CHAR
        self.writes.append(bytes(data))
        if data == protocol.REQUEST_WATER_LOGS:
            for packet in self.log_packets:
                self.callback(None, bytearray(packet))


class FakeServer:
    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.fail_posts = False
        self.expired_tokens: set[str] = set()
        self.issued = 0
        self.history: list[dict] = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/account/oauth/token/":
            body = json.loads(request.content)
            if body.get("password") == "wrong":
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.issued += 1
            return httpx.Response(
                200,
                json={"access_token": f"access{self.issued}", "refresh_token": f"refresh{self.issued}", "user": {"id": 8 if body.get("email") == "other@example.com" else 7}},
            )
        if request.headers.get("Authorization", "").removeprefix("Bearer ") in self.expired_tokens:
            return httpx.Response(401)
        if request.method == "POST" and self.fail_posts:
            return httpx.Response(500)
        return httpx.Response(200, json={"data": self.history, "metrics": []})

    def posts(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.url.path == "/account/7/log" and r.method == "POST"]


class FakeScanner:
    def __init__(self, device=None):
        self.device = device

    async def find(self, known_address=None):
        self.asked_for = known_address
        return self.device
