"""
deploy_collection.py — Run ONCE to deploy your NFT Collection on TON.

After running, copy the printed collection address into your .env as COLLECTION_ADDRESS.

Usage:
    python deploy_collection.py
"""

import asyncio
import os
from tonsdk.contract.wallet import WalletVersionEnum, Wallets
from tonsdk.utils import to_nano, bytes_to_b64str
from tonsdk.boc import Cell
import aiohttp
from dotenv import load_dotenv

load_dotenv()

MNEMONIC = os.getenv("WALLET_MNEMONIC", "").split()
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")
TONCENTER_URL = os.getenv("TONCENTER_URL", "https://toncenter.com/api/v2")

# ── Customize your collection ──────────────────────────────────────────────────
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "My NFT Collection")
COLLECTION_DESCRIPTION = os.getenv("COLLECTION_DESCRIPTION", "Promotional NFTs")
COLLECTION_IMAGE_URL = os.getenv("COLLECTION_IMAGE_URL", "")  # IPFS URL for collection image
ROYALTY_ADDRESS = os.getenv("ROYALTY_ADDRESS", "")  # Your wallet address for royalties
ROYALTY_PERCENT = int(os.getenv("ROYALTY_PERCENT", "5"))
# ──────────────────────────────────────────────────────────────────────────────


async def post(method, payload):
    headers = {"X-API-Key": TONCENTER_API_KEY, "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as s:
        async with s.post(f"{TONCENTER_URL}/{method}", json=payload, headers=headers) as r:
            data = await r.json()
            if not data.get("ok"):
                raise RuntimeError(f"API error: {data}")
            return data["result"]


async def get_seqno(address):
    try:
        result = await post("runGetMethod", {
            "address": address, "method": "seqno", "stack": []
        })
        return int(result["stack"][0][1], 16)
    except Exception:
        return 0


async def deploy_collection():
    print("🚀 Deploying NFT Collection on TON...")

    _mnemonics, _pub_k, _priv_k, wallet_contract = Wallets.from_mnemonics(
        MNEMONIC, WalletVersionEnum.v4r2, 0
    )
    owner_address = wallet_contract.address.to_string(True, True, True)
    print(f"Owner wallet: {owner_address}")

    # ── Build collection content cell (TEP-64 off-chain format) ───────────────
    # Collection metadata is stored as a URL to a JSON file
    # For simplicity we embed the metadata URL directly
    collection_content_url = COLLECTION_IMAGE_URL  # Replace with actual IPFS metadata URL

    collection_content = Cell()
    collection_content.bits.write_uint(0x01, 8)  # off-chain prefix
    collection_content.bits.write_bytes(collection_content_url.encode())

    nft_item_content = Cell()
    nft_item_content.bits.write_uint(0x01, 8)
    nft_item_content.bits.write_bytes(b"")  # Common prefix (empty, full URL per item)

    content_cell = Cell()
    content_cell.refs.append(collection_content)
    content_cell.refs.append(nft_item_content)

    # ── Royalty params ─────────────────────────────────────────────────────────
    royalty_cell = Cell()
    royalty_cell.bits.write_uint(ROYALTY_PERCENT * 100, 16)   # numerator (500 = 5%)
    royalty_cell.bits.write_uint(10000, 16)                    # denominator
    royalty_cell.bits.write_address(
        wallet_contract.address if not ROYALTY_ADDRESS else None
    )

    # ── Collection storage cell ────────────────────────────────────────────────
    # TEP-62 collection data layout:
    # owner_address | next_item_index | content | nft_item_code | royalty_params
    nft_item_code = _get_nft_item_code_cell()

    collection_data = Cell()
    collection_data.bits.write_address(wallet_contract.address)  # owner
    collection_data.bits.write_uint(0, 64)                        # next_item_index = 0
    collection_data.refs.append(content_cell)
    collection_data.refs.append(nft_item_code)
    collection_data.refs.append(royalty_cell)

    # ── Collection code (standard from TON examples) ──────────────────────────
    collection_code = _get_collection_code_cell()

    # Build StateInit
    state_init = Cell()
    state_init.bits.write_uint(0, 2)   # split_depth + special = none
    state_init.bits.write_uint(1, 1)   # has code
    state_init.refs.append(collection_code)
    state_init.bits.write_uint(1, 1)   # has data
    state_init.refs.append(collection_data)
    state_init.bits.write_uint(0, 1)   # no library

    # Derive collection address from state init
    from tonsdk.utils import Address as TAddress
    import hashlib
    state_init_bytes = state_init.to_boc(False)
    state_hash = hashlib.sha256(state_init_bytes).digest()
    collection_addr_raw = f"0:{state_hash.hex()}"
    print(f"📦 Collection address (approx): {collection_addr_raw}")
    print("  Note: Exact address computed by the network on deploy.")

    # ── Create deploy transaction ──────────────────────────────────────────────
    seqno = await get_seqno(owner_address)
    print(f"Wallet seqno: {seqno}")

    query = wallet_contract.create_transfer_message(
        to_addr=collection_addr_raw,
        amount=to_nano(0.1, "ton"),  # 0.1 TON for deploy
        seqno=seqno,
        state_init=state_init,
    )

    boc = bytes_to_b64str(query["message"].to_boc(False))
    print("Broadcasting deploy transaction...")

    headers = {"X-API-Key": TONCENTER_API_KEY, "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as s:
        async with s.post(
            f"{TONCENTER_URL}/sendBocReturnHash",
            json={"boc": boc},
            headers=headers
        ) as r:
            data = await r.json()
            if data.get("ok"):
                tx_hash = data["result"].get("hash", "?")
                print(f"\n✅ Collection deployed!")
                print(f"Tx hash: {tx_hash}")
                print(f"\n👉 Add this to your .env:")
                print(f"COLLECTION_ADDRESS={collection_addr_raw}")
            else:
                print(f"❌ Deploy failed: {data}")


def _get_nft_item_code_cell() -> Cell:
    """
    Standard NFT Item contract code (TEP-62).
    In production, use the compiled .boc from:
    https://github.com/ton-blockchain/token-contract/blob/main/nft/nft-item.fc
    """
    # Placeholder — replace with actual compiled NFT item code BOC (base64)
    # Download from: https://raw.githubusercontent.com/ton-blockchain/token-contract/main/nft/nft-item.boc
    import base64
    NFT_ITEM_CODE_BOC_B64 = os.getenv("NFT_ITEM_CODE_B64", "")
    if NFT_ITEM_CODE_BOC_B64:
        from tonsdk.boc import Cell as TCell
        return TCell.one_from_boc(base64.b64decode(NFT_ITEM_CODE_BOC_B64))
    # Return empty placeholder cell (will fail on chain — must provide real code)
    c = Cell()
    return c


def _get_collection_code_cell() -> Cell:
    """
    Standard NFT Collection contract code.
    Download compiled BOC from ton-blockchain/token-contract repo.
    """
    import base64
    NFT_COLLECTION_CODE_BOC_B64 = os.getenv("NFT_COLLECTION_CODE_B64", "")
    if NFT_COLLECTION_CODE_BOC_B64:
        from tonsdk.boc import Cell as TCell
        return TCell.one_from_boc(base64.b64decode(NFT_COLLECTION_CODE_BOC_B64))
    c = Cell()
    return c


if __name__ == "__main__":
    if not MNEMONIC or len(MNEMONIC) < 12:
        print("❌ Set WALLET_MNEMONIC in .env first!")
    else:
        asyncio.run(deploy_collection())
