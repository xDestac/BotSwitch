"""Cliente minimo de Amazon Product Advertising API 5.0 (SigV4).

Sin dependencias externas: firma con hmac/sha256 y llama a SearchItems.
Documentacion: https://webservices.amazon.com/paapi5/documentation/
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

HOST = "webservices.amazon.es"
REGION = "eu-west-1"
PATH = "/paapi5/searchitems"
TARGET = "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.SearchItems"
SERVICE = "ProductAdvertisingAPI"


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date: str, region: str) -> bytes:
    key = _hmac(("AWS4" + secret_key).encode("utf-8"), date)
    key = _hmac(key, region)
    key = _hmac(key, SERVICE)
    return _hmac(key, "aws4_request")


def build_headers(
    access_key: str,
    secret_key: str,
    payload: dict,
    *,
    host: str = HOST,
    region: str = REGION,
    path: str = PATH,
    target: str = TARGET,
    now: datetime | None = None,
) -> tuple[dict[str, str], str]:
    """Devuelve (cabeceras, cuerpo JSON) listos para el POST."""
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    date = stamp[:8]

    canonical_headers = (
        "content-encoding:identity\n"
        "content-type:application/json; charset=utf-8\n"
        f"host:{host}\n"
        f"x-amz-date:{stamp}\n"
        f"x-amz-target:{target}\n"
    )
    signed_headers = "content-encoding;content-type;host;x-amz-date;x-amz-target"
    payload_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical_request = "POST\n" + path + "\n\n" + canonical_headers + "\n" + signed_headers + "\n" + payload_hash
    scope = f"{date}/{region}/{SERVICE}/aws4_request"
    string_to_sign = (
        "AWS4-HMAC-SHA256\n" + stamp + "\n" + scope + "\n"
        + hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    )
    signature = hmac.new(
        _signing_key(secret_key, date, region), string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    headers = {
        "content-encoding": "identity",
        "content-type": "application/json; charset=utf-8",
        "x-amz-date": stamp,
        "x-amz-target": target,
        "authorization": authorization,
    }
    return headers, body


def make_payload(keywords: str, partner_tag: str, marketplace: str = "www.amazon.es",
                 count: int = 10, search_index: str = "VideoGames") -> dict:
    return {
        "Keywords": keywords,
        "SearchIndex": search_index,
        "ItemCount": max(1, min(int(count), 10)),
        "PartnerTag": partner_tag,
        "PartnerType": "Associates",
        "Marketplace": marketplace,
        "Resources": [
            "ItemInfo.Title",
            "ItemInfo.ExternalIds",
            "Offers.Listings.Price",
            "Images.Primary.Medium",
        ],
    }


def parse_response(data: dict) -> list[dict]:
    result = data.get("SearchResult") or data.get("ItemsResult") or {}
    items = result.get("Items") or []
    parsed: list[dict] = []
    for item in items:
        title = (((item.get("ItemInfo") or {}).get("Title") or {}).get("DisplayValue")) or ""
        listings = (item.get("Offers") or {}).get("Listings") or []
        price = None
        if listings:
            amount = (listings[0].get("Price") or {}).get("Amount")
            if isinstance(amount, (int, float)):
                price = round(float(amount), 2)
        image = ((item.get("Images") or {}).get("Primary") or {}).get("Medium", {}).get("URL")
        parsed.append({
            "asin": item.get("ASIN"),
            "title": title,
            "url": item.get("DetailPageURL"),
            "price": price,
            "image": image,
        })
    return parsed


def error_message(data: dict) -> str:
    errors = data.get("Errors") or []
    if not errors:
        return ""
    return "; ".join(f"{e.get('Code')}: {e.get('Message')}" for e in errors)


def search_items(
    *,
    access_key: str,
    secret_key: str,
    partner_tag: str,
    keywords: str,
    marketplace: str = "www.amazon.es",
    region: str = "eu-west-1",
    count: int = 10,
    timeout: int = 20,
) -> list[dict]:
    payload = make_payload(keywords, partner_tag, marketplace, count)
    headers, body = build_headers(access_key, secret_key, payload, region=region)
    request = urllib.request.Request(
        "https://" + HOST + PATH,
        data=body.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            detail = error_message(json.loads(raw))
        except ValueError:
            detail = raw[:300]
        raise RuntimeError(f"PA-API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"PA-API sin conexion: {exc}") from exc
    if data.get("Errors"):
        raise RuntimeError("PA-API: " + error_message(data))
    return parse_response(data)
