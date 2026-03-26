import json
import logging
import os
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

import azure.functions as func
import requests
from requests import HTTPError, RequestException

app = func.FunctionApp()

POCKETBASE_URL = os.getenv("POCKETBASE_URL", "https://mutations-api.5con.club").rstrip("/")
POCKETBASE_SERVICE_TOKEN = os.getenv("POCKETBASE_SERVICE_TOKEN")
POCKETBASE_ADMIN_EMAIL = os.getenv("POCKETBASE_ADMIN_EMAIL")
POCKETBASE_ADMIN_PASSWORD = os.getenv("POCKETBASE_ADMIN_PASSWORD")

POCKETBASE_TIMEOUT = float(os.getenv("POCKETBASE_TIMEOUT", "10"))
API_KEY_COLLECTION = os.getenv("POCKETBASE_API_KEY_COLLECTION", "mutationapikeys")
MUTATIONS_COLLECTION = os.getenv("POCKETBASE_MUTATIONS_COLLECTION", "mutations")

_admin_token: Optional[str] = None
_admin_token_expiry: float = 0.0


def _get_admin_headers() -> Dict[str, str]:
    """Return an Authorization header for PocketBase."""
    global _admin_token, _admin_token_expiry

    # Service token (no expiry, preferred in production)
    if POCKETBASE_SERVICE_TOKEN:
        return {"Authorization": f"Bearer {POCKETBASE_SERVICE_TOKEN}"}

    if not POCKETBASE_ADMIN_EMAIL or not POCKETBASE_ADMIN_PASSWORD:
        raise RuntimeError(
            "PocketBase credentials are required. Provide POCKETBASE_SERVICE_TOKEN or admin email/password."
        )

    # Reuse admin JWT if still “fresh”
    if _admin_token and time.time() < _admin_token_expiry - 60:
        return {"Authorization": f"Bearer {_admin_token}"}

    auth_payload = {
        "identity": POCKETBASE_ADMIN_EMAIL,
        "password": POCKETBASE_ADMIN_PASSWORD,
    }
    resp = requests.post(
        f"{POCKETBASE_URL}/api/admins/auth-with-password",
        json=auth_payload,
        timeout=POCKETBASE_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    token = data.get("token")
    if not token:
        raise RuntimeError("PocketBase authentication response missing token")

    _admin_token = token
    # PocketBase admin tokens last 1 hour by default; refresh a bit earlier.
    _admin_token_expiry = time.time() + 50 * 60
    return {"Authorization": f"Bearer {token}"}


def _collect_records(
    collection: str,
    *,
    per_page: int = 200,
    filters: Optional[str] = None,
    sort: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Fetch records from a PocketBase collection, optionally across pages."""
    records: List[Dict[str, Any]] = []
    page = 1

    while True:
        params = {
            "page": str(page),
            "perPage": str(per_page),
        }
        if filters:
            params["filter"] = filters
        if sort:
            params["sort"] = sort

        resp = requests.get(
            f"{POCKETBASE_URL}/api/collections/{collection}/records",
            headers=_get_admin_headers(),
            params=params,
            timeout=POCKETBASE_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        items: Iterable[Dict[str, Any]] = payload.get("items", [])
        records.extend(items)

        if limit and len(records) >= limit:
            return records[:limit]

        total_pages = payload.get("totalPages") or payload.get("total_pages") or 1
        if page >= total_pages:
            break
        page += 1

    return records


def validate_api_key(req: func.HttpRequest) -> bool:
    """Validate the caller’s API key using the `mutationapikeys` collection."""
    api_key = req.headers.get("x-api-key")
    if not api_key:
        return False

    try:
        filters = f'apikey="{api_key}" && active = true'
        records = _collect_records(
            API_KEY_COLLECTION,
            per_page=1,
            filters=filters,
            limit=1,
        )
        return bool(records)
    except RequestException as exc:
        logging.error("PocketBase API key validation error: %s", exc)
        return False


def get_mutations_from_pocketbase(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Fetch mutation records from PocketBase, sorted newest first."""
    entries = _collect_records(
        MUTATIONS_COLLECTION,
        sort="-timestamp",
        limit=limit,
    )
    for entry in entries:
        ts = entry.get("timestamp")
        if isinstance(ts, str):
            entry["Timestamp"] = ts
        elif isinstance(ts, (int, float)):
            entry["Timestamp"] = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(ts, datetime):
            entry["Timestamp"] = ts.strftime("%Y-%m-%d %H:%M:%S")
    return entries


def process_entries(entries: List[Dict[str, Any]]) -> None:
    """Augment records with mutation ids, expedition ids, etc."""
    for entry in entries:
        mutation = (entry.get("mutation") or "").lower()
        expedition = (entry.get("expedition") or "").lower()

        entry["mutationid"] = {
            "eternal": "Voi",
            "hellfire": "Fir",
            "overgrown": "Nat",
            "icebound": "Ice",
        }.get(mutation, "Unknown")

        expedition_map = {
            "amrine excavation": "DungeonAmrine",
            "garden of genesis": "DungeonEdengrove00",
            "starstone barrows": "DungeonShatteredObelisk",
            "the depths": "DungeonRestlessShores01",
            "lazarus instrumentality": "DungeonReekwater00",
            "dynasty shipyard": "DungeonEbonscale00",
            "barnacles and blackpowder": "DungeonCutlassKeys00",
            "the ennead": "DungeonBrimstoneSands00",
            "the empyrean forge": "DungeonGreatCleave01",
            "glacial tarn": "DungeonGreatCleave00",
            "tempest's heart": "DungeonShatterMtn00",
            "savage divide": "DungeonFirstLight01",
        }
        entry["expedition_id"] = expedition_map.get(expedition, "Unknown")

        promotion = entry.get("promotion") or ""
        entry["curse_plain"] = promotion.split()[0] if promotion else ""


def format_response(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build the JSON payload expected by callers."""
    expeditions = []
    for entry in entries:
        expeditions.append(
            {
                "expedition": entry.get("expedition"),
                "expedition_id": entry.get("expedition_id"),
                "mutation": entry.get("mutation"),
                "mutation_id": entry.get("mutationid"),
                "promotion": entry.get("curse"),
                "curse": entry.get("promotion"),
                "curse_name": entry.get("curse_plain"),
                "timestamp": entry.get("Timestamp"),
            }
        )
    return {"expeditions": expeditions}


@app.route(route="v2/mutations/current", auth_level=func.AuthLevel.ANONYMOUS)
def current_mutations(req: func.HttpRequest) -> func.HttpResponse:
    """Return the most recent 3 mutation records."""
    logging.info("Processing request for current mutations")

    if not validate_api_key(req):
        return func.HttpResponse("Invalid or missing API key", status_code=401)

    try:
        entries = get_mutations_from_pocketbase(limit=3)
        if not entries:
            logging.warning("No entries found in PocketBase.")
            return func.HttpResponse("No entries found.", status_code=404)

        process_entries(entries)
        response = format_response(entries)
        return func.HttpResponse(json.dumps(response), mimetype="application/json")

    except (HTTPError, RequestException) as exc:
        logging.error("PocketBase request failed: %s", exc)
        return func.HttpResponse(
            f"PocketBase request failed: {exc}",
            status_code=502,
        )
    except Exception as exc:
        logging.error("Unhandled error in current_mutations: %s", exc, exc_info=True)
        return func.HttpResponse(
            f"An error occurred: {exc}",
            status_code=500,
        )


@app.route(route="v2/mutations/history", auth_level=func.AuthLevel.ANONYMOUS)
def mutation_history(req: func.HttpRequest) -> func.HttpResponse:
    """Return mutation history. Supports ?amount= and ?show_all=true."""
    logging.info("Processing request for mutation history")

    if not validate_api_key(req):
        return func.HttpResponse("Invalid or missing API key", status_code=401)
    entries: List[Dict[str, Any]] = []
    try:
        show_all = req.params.get("show_all", "").lower() == "true"

        if show_all:
            max_records = int(os.getenv("MUTATION_HISTORY_MAX", "1000"))
        else:
            requested = req.params.get("amount")
            amount = 3
            try:
                amount = max(1, int(requested)) if requested else amount
            except (TypeError, ValueError):
                logging.warning("Invalid amount '%s'; using %d", requested, amount)
            max_records = amount

        entries = get_mutations_from_pocketbase(limit=max_records if max_records > 0 else None)
        logging.info(f"found {len(entries)}")
        print(f"found {len(entries)}")

        if not entries:
            logging.warning("No entries found in PocketBase.")
            return func.HttpResponse(json.dumps({"expeditions": []}), mimetype="application/json")

        # PocketBase already sorted newest first; ensure ordering if limit overshot while paging.
        entries.sort(key=lambda x: x.get("Timestamp", ""), reverse=True)
        process_entries(entries)
        response = format_response(entries)

        logging.info("Successfully processed %d entries", len(entries))
        return func.HttpResponse(json.dumps(response), mimetype="application/json")

    except (HTTPError, RequestException) as exc:
        logging.error("PocketBase request failed: %s", exc, exc_info=True)
        return func.HttpResponse(
            json.dumps({"error": "PocketBase error", "message": str(exc)}),
            status_code=502,
            mimetype="application/json",
        )
    except Exception as exc:
        logging.error("Unhandled error in mutation_history: %s", exc, exc_info=True)
        return func.HttpResponse(
            json.dumps({"error": "Internal server error", "message": str(exc)}),
            status_code=500,
            mimetype="application/json",
        )
