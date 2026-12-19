import json

import httpx


class FakeSparky:
    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.fail = False
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("Authorization") != "Bearer key":
            return httpx.Response(401)
        if self.fail:
            return httpx.Response(500)
        return httpx.Response(200, json={"water_ml": 0})

    def added(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.method == "POST"]
