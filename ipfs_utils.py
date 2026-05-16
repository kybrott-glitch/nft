"""
IPFS utilities using Pinata API.
Uploads images and JSON metadata, returns ipfs:// or gateway URLs.
"""

import os
import json
import aiohttp
from dotenv import load_dotenv

load_dotenv()

PINATA_API_KEY = os.getenv("PINATA_API_KEY", "")
PINATA_SECRET = os.getenv("PINATA_SECRET", "")
PINATA_GATEWAY = os.getenv("PINATA_GATEWAY", "https://gateway.pinata.cloud/ipfs")

PINATA_PIN_FILE_URL = "https://api.pinata.cloud/pinning/pinFileToIPFS"
PINATA_PIN_JSON_URL = "https://api.pinata.cloud/pinning/pinJSONToIPFS"


def _pinata_headers(is_json: bool = False) -> dict:
    h = {
        "pinata_api_key": PINATA_API_KEY,
        "pinata_secret_api_key": PINATA_SECRET,
    }
    if is_json:
        h["Content-Type"] = "application/json"
    return h


async def upload_to_ipfs(file_bytes: bytes, filename: str) -> str:
    """
    Upload raw bytes to IPFS via Pinata.
    Returns a public gateway URL string.
    """
    if not PINATA_API_KEY:
        raise ValueError("PINATA_API_KEY not set in .env")

    form = aiohttp.FormData()
    form.add_field(
        "file",
        file_bytes,
        filename=filename,
        content_type=_guess_mime(filename),
    )
    form.add_field(
        "pinataMetadata",
        json.dumps({"name": filename}),
        content_type="application/json",
    )

    async with aiohttp.ClientSession() as session:
        async with session.post(
            PINATA_PIN_FILE_URL,
            data=form,
            headers=_pinata_headers(is_json=False),
        ) as resp:
            if resp.status != 200:
                text = await resp.text()
                raise RuntimeError(f"Pinata upload failed ({resp.status}): {text}")
            data = await resp.json()
            cid = data["IpfsHash"]
            return f"{PINATA_GATEWAY}/{cid}"


async def upload_metadata(metadata: dict) -> str:
    """
    Upload NFT metadata JSON to IPFS via Pinata.
    metadata should follow the standard format:
        {"name": ..., "description": ..., "image": ..., "attributes": [...]}
    Returns a public gateway URL string.
    """
    if not PINATA_API_KEY:
        raise ValueError("PINATA_API_KEY not set in .env")

    payload = {
        "pinataContent": metadata,
        "pinataMetadata": {"name": f"{metadata.get('name', 'nft')}_metadata.json"},
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(
            PINATA_PIN_JSON_URL,
            json=payload,
            headers=_pinata_headers(is_json=True),
        ) as resp:
            if resp.status != 200:
                text = await resp.text()
                raise RuntimeError(f"Pinata metadata upload failed ({resp.status}): {text}")
            data = await resp.json()
            cid = data["IpfsHash"]
            return f"{PINATA_GATEWAY}/{cid}"


def _guess_mime(filename: str) -> str:
    ext = filename.lower().split(".")[-1]
    return {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "gif": "image/gif",
        "webp": "image/webp",
    }.get(ext, "application/octet-stream")
