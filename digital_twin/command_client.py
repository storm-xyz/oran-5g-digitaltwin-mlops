"""Fetches RIC commands from the API in the background, so an API outage never slows the twin."""

import json
import logging
import os
import queue
import threading
import urllib.request

logger = logging.getLogger(__name__)
POLL_SEC = 1.0


class CommandClient:
    def __init__(self, base_url: str, api_key: str):
        self._url, self._key = base_url.rstrip("/"), api_key
        self._queue: "queue.Queue[dict]" = queue.Queue()
        self._stop = threading.Event()
        self._after = -1  # -1: start after the newest command, old ones are not replayed
        threading.Thread(target=self._run, name="ric-commands", daemon=True).start()

    def _fetch(self) -> None:
        request = urllib.request.Request(f"{self._url}/api/ran/commands?after={self._after}",
                                         headers={"X-API-Key": self._key})
        with urllib.request.urlopen(request, timeout=3) as response:
            body = json.loads(response.read())
        for command in body["commands"]:
            self._queue.put(command)
        self._after = body["last_id"]

    def _run(self) -> None:
        reachable = None
        while not self._stop.wait(POLL_SEC):
            try:
                self._fetch()
                ok = True
            except Exception as e:  # network errors and bad answers alike: try again
                ok, error = False, e
            if ok != reachable:
                logger.info("Listening for RIC commands." if ok else f"RIC commands unavailable: {error}")
                reachable = ok

    def pending(self) -> list:
        commands = []
        while True:
            try:
                commands.append(self._queue.get_nowait())
            except queue.Empty:
                return commands

    def close(self) -> None:
        self._stop.set()


def from_env():
    url, key = os.getenv("FASTAPI_URL"), os.getenv("API_KEY")
    return CommandClient(url, key) if url and key else None
