"""Accès à l'API Game Data de Blizzard (bibliothèque standard uniquement).

L'API de WoW Forever n'est pas documentée officiellement : namespace dynamic-forever-{région}
pour les enchères, rattachées à des « rulesets » et non à des royaumes.
"""
from __future__ import annotations

import base64
import gzip
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

TOKEN_URL = "https://oauth.battle.net/token"
USER_AGENT = "Criee/1.0 (+https://github.com)"


class ApiError(Exception):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} sur {url} {body[:200]}")
        self.status = status


class Blizzard:
    def __init__(self, region: str, client_id: str | None = None, client_secret: str | None = None,
                 base_url: str | None = None, token_url: str | None = None, retries: int = 3, backoff: float = 2.0):
        self.region = region
        self.client_id = client_id or os.environ.get("BLIZZARD_CLIENT_ID", "")
        self.client_secret = client_secret or os.environ.get("BLIZZARD_CLIENT_SECRET", "")
        self.base_url = (base_url or os.environ.get("CRIEE_API_BASE") or f"https://{region}.api.blizzard.com").rstrip("/")
        self.token_url = token_url or os.environ.get("CRIEE_TOKEN_URL") or TOKEN_URL
        self.retries = retries
        self.backoff = backoff
        self._lock = threading.Lock()
        self._token = None
        self._token_exp = 0.0
        self.calls = 0

    # -- jeton OAuth (client credentials) --------------------------------------------------
    def token(self) -> str:
        with self._lock:
            return self._get_token()

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        if not self.client_id or not self.client_secret:
            raise SystemExit("BLIZZARD_CLIENT_ID et BLIZZARD_CLIENT_SECRET manquent (secrets GitHub).")
        auth = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        req = urllib.request.Request(
            self.token_url, data=b"grant_type=client_credentials", method="POST",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": USER_AGENT})
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read().decode())
                break
            except urllib.error.HTTPError as e:
                if e.code in (400, 401, 403):
                    raise SystemExit(f"Blizzard refuse la clé API (HTTP {e.code}) : vérifie les deux secrets GitHub.")
                if attempt == self.retries:
                    raise ApiError(e.code, self.token_url)
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == self.retries:
                    raise
            time.sleep(min(30, 2 ** attempt * self.backoff))
        self._token = data["access_token"]
        self._token_exp = time.time() + int(data.get("expires_in", 3600))
        return self._token

    # -- requêtes ------------------------------------------------------------------------------
    def get(self, path: str, namespace: str, params: dict | None = None,
            if_modified_since: str | None = None, retries: int | None = None) -> tuple[int, dict | None, str | None]:
        """Renvoie (statut, json, Last-Modified). Statut 304 : rien de neuf ; 404 : introuvable."""
        q = {"namespace": namespace}
        if params:
            q.update(params)
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(q)}"
        last_err = None
        retries = self.retries if retries is None else retries
        for attempt in range(retries + 1):
            headers = {"Authorization": f"Bearer {self.token()}", "User-Agent": USER_AGENT,
                       "Accept-Encoding": "gzip"}
            if if_modified_since:
                headers["If-Modified-Since"] = if_modified_since
            req = urllib.request.Request(url, headers=headers)
            self.calls += 1
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    raw = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    return r.status, json.loads(raw.decode("utf-8")), r.headers.get("Last-Modified")
            except urllib.error.HTTPError as e:
                if e.code == 304:
                    return 304, None, if_modified_since
                if e.code == 404:
                    return 404, None, None
                if e.code == 401:
                    self._token = None
                body = e.read().decode("utf-8", "replace") if e.fp else ""
                last_err = ApiError(e.code, url, body)
                if e.code not in (401, 429, 500, 502, 503, 504):
                    raise last_err
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, ValueError) as e:
                last_err = e
            if attempt < retries:
                time.sleep(min(30, 2 ** attempt * self.backoff))
        raise last_err  # type: ignore[misc]


def parse_http_date(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(parsedate_to_datetime(value).timestamp())
    except (TypeError, ValueError):
        return None
