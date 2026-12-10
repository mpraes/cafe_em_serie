"""Busca o HTML da página do produto, com timeout e sem sair do domínio."""

from __future__ import annotations

import gzip
import urllib.error
import urllib.request
from urllib.parse import urlparse

from cafe_em_serie.catalog import HTTP_TIMEOUT_SECONDS, USER_AGENT
from cafe_em_serie.parse import CollectionProblem


def fetch_html(url: str, timeout: int = HTTP_TIMEOUT_SECONDS) -> str:
    expected_host = urlparse(url).netloc
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_host = urlparse(response.geturl()).netloc
            status = getattr(response, "status", 200)
            body = response.read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise CollectionProblem("unavailable", "A página do produto respondeu 404") from exc
        raise CollectionProblem("error", f"HTTP {exc.code} ao consultar a página") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CollectionProblem("error", "Falha de rede ou timeout ao consultar a página") from exc

    if final_host != expected_host:
        raise CollectionProblem("error", f"A resposta saiu do domínio esperado: {final_host}")
    if status >= 400:
        raise CollectionProblem("error", f"HTTP {status} ao consultar a página")
    return body.decode("utf-8", errors="replace")
