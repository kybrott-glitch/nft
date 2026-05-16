"""
TON blockchain utilities.
Uses tonsdk for signing and TON Center HTTP API for broadcasting.
"""

import os
import time
import base64
import aiohttp
import asyncio
from tonsdk.contract.wallet import WalletVersionEnum, Wallets
from tonsdk.utils import to_nano, bytes_to_b64str
from tonsdk.boc import Cell
from tonsdk.contract.token.nft import NFTItem, NFTCollection
from pytoniq_core import Address
from dotenv import load_dotenv

load_dotenv()

MNEMONIC = os.getenv("WALLET_MNEMONIC", "").split()
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")
TONCENTER_URL = os.getenv(
    "TONCENTER_URL", "https://toncenter.com/api/v2"  # mainnet; use testnet.toncenter.com for testnet
)
COLLECTION_ADDRESS = os.getenv("COLLECTION_ADDRESS", "")  # Your deployed NFT collection


class TONWallet:
    """Manages a single TON wallet from mnemonic."""

    def __init__(self):
        if not MNEMONIC or len(MNEMONIC) < 12:
            raise ValueError("WALLET_MNEMONIC not set or too short in .env")

        _mnemonics, _pub_k, _priv_k, self._wallet = Wallets.from_mnemonics(
            MNEMONIC, WalletVersionEnum.v4r2, 0
        )
        self.address = self._wallet.address.to_string(True, True, True)

    @property
    def wallet(self):
        return self._wallet


async def _toncenter_post(method: str, payload: dict) -> dict:
    headers = {"X-API-Key": TONCENTER_API_KEY, "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{TONCENTER_URL}/{method}", json=payload, headers=headers
        ) as resp:
            data = await resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"TON API error: {data.get('error', data)}")
            return data["result"]


async def _toncenter_get(method: str, params: dict = None) -> dict:
    headers = {"X-API-Key": TONCENTER_API_KEY}
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{TONCENTER_URL}/{method}", params=params or {}, headers=headers
        ) as resp:
            data = await resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"TON API error: {data.get('error', data)}")
            return data["result"]


async def get_wallet_balance(address: str) -> float:
    """Returns wallet balance in TON."""
    info = await _toncenter_get("getAddressInformation", {"address": address})
    balance_nano = int(info.get("balance", 0))
    return balance_nano / 1e9


async def _get_seqno(address: str) -> int:
    try:
        result = await _toncenter_get("runGetMethod", {})
        # Use getWalletInformation instead
    except Exception:
        pass
    try:
        result = await _toncenter_post("runGetMethod", {
            "address": address,
            "method": "seqno",
            "stack": []
        })
        return int(result["stack"][0][1], 16)
    except Exception:
        return 0


async def _broadcast(boc_b64: str) -> str:
    """Broadcast a signed BOC and return tx hash."""
    result = await _toncenter_post("sendBocReturnHash", {"boc": boc_b64})
    return result.get("hash", "unknown")


async def mint_nft(wallet: TONWallet, metadata_url: str, royalty_percent: int = 5) -> dict:
    """
    Deploys a new NFT item under COLLECTION_ADDRESS.
    Returns {"nft_address": str, "tx_hash": str}
    """
    if not COLLECTION_ADDRESS:
        raise ValueError("COLLECTION_ADDRESS not set in .env — deploy a collection first.")

    seqno = await _get_seqno(wallet.address)

    # Build NFT deploy payload
    # amount: 0.05 TON to cover NFT deploy gas
    nft_amount = to_nano(0.05, "ton")
    forward_amount = to_nano(0.01, "ton")

    # Encode metadata URL as on-chain cell
    meta_cell = Cell()
    meta_cell.bits.write_uint(0x01, 8)  # off-chain content prefix
    meta_cell.bits.write_bytes(metadata_url.encode())

    # Build mint message to collection contract
    # Standard TEP-62 mint op
    body = Cell()
    body.bits.write_uint(1, 32)   # op: deploy_new_nft
    body.bits.write_uint(0, 64)   # query_id
    body.bits.write_uint(0, 64)   # item_index (0 = auto, collection assigns)
    body.bits.write_coins(nft_amount)
    body.refs.append(meta_cell)

    query = wallet.wallet.create_transfer_message(
        to_addr=COLLECTION_ADDRESS,
        amount=to_nano(0.07, "ton"),
        seqno=seqno,
        payload=body,
    )

    boc = bytes_to_b64str(query["message"].to_boc(False))
    tx_hash = await _broadcast(boc)

    # Wait a bit then resolve NFT address (collection generates deterministically)
    await asyncio.sleep(8)
    nft_address = await _get_latest_nft_from_collection(COLLECTION_ADDRESS)

    return {"nft_address": nft_address, "tx_hash": tx_hash}


async def _get_latest_nft_from_collection(collection_address: str) -> str:
    """Get the latest NFT item address minted in the collection."""
    # Call get_collection_data to get next_item_index
    result = await _toncenter_post("runGetMethod", {
        "address": collection_address,
        "method": "get_collection_data",
        "stack": []
    })
    stack = result["stack"]
    next_index = int(stack[0][1], 16)
    current_index = max(0, next_index - 1)

    # get_nft_address_by_index
    addr_result = await _toncenter_post("runGetMethod", {
        "address": collection_address,
        "method": "get_nft_address_by_index",
        "stack": [["num", str(current_index)]]
    })
    cell_b64 = addr_result["stack"][0][1]
    # Decode address from cell
    cell_bytes = base64.b64decode(cell_b64)
    # Parse address from slice — simplified extraction
    addr_str = _parse_address_from_cell_bytes(cell_bytes, collection_address, current_index)
    return addr_str


def _parse_address_from_cell_bytes(cell_bytes: bytes, fallback_collection: str, index: int) -> str:
    """
    Parse TON address from raw cell bytes returned by runGetMethod.
    Falls back to a descriptive placeholder if parsing fails.
    """
    try:
        # TON address in cell: 2 bit anycast=0, 8 bit workchain, 256 bit hash
        # Skip BOC header bytes (typically 2–4 bytes) then extract
        # This is a simplified parser; use pytoniq for production
        if len(cell_bytes) >= 36:
            workchain = cell_bytes[-33] if cell_bytes[-33] < 128 else cell_bytes[-33] - 256
            addr_hash = cell_bytes[-32:]
            raw = f"{workchain}:{addr_hash.hex()}"
            return raw
    except Exception:
        pass
    return f"collection={fallback_collection}:index={index}"


async def send_nft(wallet: TONWallet, nft_address: str, recipient: str) -> dict:
    """
    Transfer an NFT item to a recipient address.
    Standard TEP-62 transfer.
    Returns {"tx_hash": str}
    """
    seqno = await _get_seqno(wallet.address)

    # TEP-62 transfer body
    body = Cell()
    body.bits.write_uint(0x5fcc3d14, 32)  # op: transfer
    body.bits.write_uint(int(time.time()), 64)  # query_id = timestamp
    body.bits.write_address(Address(recipient))   # new_owner
    body.bits.write_address(None)                  # response_destination (None = no response)
    body.bits.write_bit(0)                         # custom_payload = None
    body.bits.write_coins(to_nano(0.01, "ton"))    # forward_amount
    body.bits.write_bit(0)                         # forward_payload = None

    query = wallet.wallet.create_transfer_message(
        to_addr=nft_address,
        amount=to_nano(0.05, "ton"),
        seqno=seqno,
        payload=body,
    )

    boc = bytes_to_b64str(query["message"].to_boc(False))
    tx_hash = await _broadcast(boc)
    return {"tx_hash": tx_hash}
