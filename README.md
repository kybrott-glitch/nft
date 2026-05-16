# 🎨 TON NFT Telegram Bot

Mint NFTs on the TON blockchain from any image and airdrop them to multiple wallet addresses — all from a single Telegram bot, using one wallet.

---

## Features

- `/mint` — Upload an image → set name, description, royalty → mint NFT on TON
- `/bulksend` — Airdrop the last minted NFT to up to 100 addresses in one command
- `/wallet` — View your bot wallet address and TON balance
- `/status` — Show last minted NFT address and metadata URL
- Admin-only access (whitelist by Telegram user ID)
- Images stored permanently on IPFS via Pinata
- Runs as a `systemd` service on your VPS

---

## Architecture

```
Telegram Bot (python-telegram-bot)
       │
       ├─ Upload image → Pinata IPFS
       ├─ Upload metadata JSON → Pinata IPFS  
       ├─ Mint NFT → TON Collection contract (via TON Center API)
       └─ Transfer NFT → Recipient addresses (TEP-62 transfer)
```

---

## Prerequisites

| What | Where |
|------|-------|
| Telegram Bot Token | [@BotFather](https://t.me/BotFather) → `/newbot` |
| TON Center API Key | [toncenter.com](https://toncenter.com) (free tier available) |
| Pinata Account | [pinata.cloud](https://pinata.cloud) (free 1GB) |
| TON Wallet (24-word mnemonic) | [Tonkeeper](https://tonkeeper.com) or any TON wallet |
| VPS with Python 3.10+ | Ubuntu 22.04 recommended |

---

## Setup

### Step 1 — Clone & configure

```bash
git clone <your-repo> ton-nft-bot
cd ton-nft-bot
cp .env.example .env
nano .env          # Fill in all values
```

Required `.env` values:
```
BOT_TOKEN=          # From @BotFather
ADMIN_IDS=          # Your Telegram user ID (get from @userinfobot)
WALLET_MNEMONIC=    # 24-word seed phrase of your signing wallet
TONCENTER_API_KEY=  # From toncenter.com
PINATA_API_KEY=     # From pinata.cloud
PINATA_SECRET=      # From pinata.cloud
```

### Step 2 — Download NFT contract code

The standard TON NFT contracts are needed for collection deployment:

```bash
# Download compiled BOC files
curl -L https://raw.githubusercontent.com/ton-blockchain/token-contract/main/nft/nft-collection.boc -o nft-collection.boc
curl -L https://raw.githubusercontent.com/ton-blockchain/token-contract/main/nft/nft-item.boc -o nft-item.boc

# Convert to base64 and add to .env
echo "NFT_COLLECTION_CODE_B64=$(base64 -w0 nft-collection.boc)" >> .env
echo "NFT_ITEM_CODE_B64=$(base64 -w0 nft-item.boc)" >> .env
```

### Step 3 — Fund your wallet

Send at least **0.5 TON** to your wallet address. Each mint costs ~0.07 TON, each transfer ~0.05 TON.

Check your address: `python3 -c "from ton_utils import TONWallet; import asyncio; w=TONWallet(); print(w.address)"`

### Step 4 — Deploy NFT Collection (one time)

```bash
# Set collection metadata in .env first:
# COLLECTION_NAME, COLLECTION_DESCRIPTION, COLLECTION_IMAGE_URL

python3 deploy_collection.py
```

Copy the printed collection address into `.env`:
```
COLLECTION_ADDRESS=0:abc123...
```

### Step 5 — Install & start on VPS

```bash
chmod +x setup.sh
sudo ./setup.sh
```

The bot runs as a `systemd` service and auto-restarts on crash/reboot.

---

## Usage

1. Open your bot in Telegram
2. `/start` — See available commands
3. `/mint` — Follow the 4-step wizard to mint an NFT
4. `/bulksend` — Paste wallet addresses (one per line) to airdrop

### Bulk send example
After minting, send `/bulksend` and paste:
```
EQD4FPq-PRDieyQKkizFTRtSDyucUIqrj0v_zXJmqaDp6986
UQBWzktrtz3woJ7IaFvnxGbKHEBFEDFDf0GNcKHjXHgbOsJj
EQCGScrZe1xbyWqWDvdI6mzP-GA_K2kcZ_C2jdS0lTSWTi13
```

The bot sends the NFT to each address sequentially (3-second delay between sends to avoid TON rate limits).

---

## Logs

```bash
journalctl -u ton-nft-bot -f
```

---

## Testnet First!

To test without spending real TON:
1. Set `TONCENTER_URL=https://testnet.toncenter.com/api/v2` in `.env`
2. Get testnet TON from [@testgiver_ton_bot](https://t.me/testgiver_ton_bot)
3. Switch to mainnet URL when ready

---

## Cost Estimates (Mainnet)

| Action | TON Cost |
|--------|----------|
| Deploy collection | ~0.1 TON |
| Mint one NFT | ~0.07 TON |
| Transfer one NFT | ~0.05 TON |
| Airdrop to 50 addresses | ~2.5 TON |

---

## Security

- `.env` contains your mnemonic — never share it or commit it to git
- Add `.env` to `.gitignore`
- Only users listed in `ADMIN_IDS` can use the bot
- Run the bot as a non-root user on your VPS

---

## TON Resources

- [TON Documentation](https://docs.ton.org)
- [TEP-62 NFT Standard](https://github.com/ton-blockchain/TEPs/blob/master/text/0062-nft-standard.md)
- [TON Center API](https://toncenter.com/api/v2/)
- [tonsdk Python Library](https://github.com/tonfactory/tonsdk)
