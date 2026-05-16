"""
TON NFT Telegram Bot
Commands:
  /start          - Welcome message
  /mint           - Start NFT minting flow (upload image → set name/desc → mint)
  /send <addr>    - Send last minted NFT to one address
  /bulksend       - Send last minted NFT to multiple addresses (promo drop)
  /wallet         - Show bot wallet address & balance
  /status         - Show last mint/send status
"""

import logging
import os
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler, ContextTypes, filters
)
from dotenv import load_dotenv
from ton_utils import TONWallet, mint_nft, send_nft, get_wallet_balance
from ipfs_utils import upload_to_ipfs, upload_metadata

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x]

# Conversation states
(
    WAITING_IMAGE,
    WAITING_NAME,
    WAITING_DESCRIPTION,
    WAITING_ROYALTY,
    CONFIRM_MINT,
    WAITING_BULK_ADDRESSES,
) = range(6)


def admin_only(func):
    """Decorator to restrict commands to admins."""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id not in ADMIN_IDS:
            await update.message.reply_text("⛔ Unauthorized. This bot is private.")
            return
        return await func(update, context)
    return wrapper


# ─── /start ──────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "🎨 *TON NFT Minter Bot*\n\n"
        "Mint NFTs on TON blockchain and airdrop them to multiple addresses.\n\n"
        "*Commands:*\n"
        "/mint — Mint a new NFT from an image\n"
        "/bulksend — Airdrop last minted NFT to many wallets\n"
        "/wallet — View wallet address & balance\n"
        "/status — Last operation status\n"
        "/cancel — Cancel current operation"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ─── /wallet ─────────────────────────────────────────────────────────────────

@admin_only
async def wallet_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Fetching wallet info...")
    try:
        wallet = TONWallet()
        address = wallet.address
        balance = await get_wallet_balance(address)
        await update.message.reply_text(
            f"💎 *Wallet Info*\n\n"
            f"`{address}`\n\n"
            f"Balance: `{balance:.4f} TON`",
            parse_mode="Markdown"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")


# ─── /mint flow ──────────────────────────────────────────────────────────────

@admin_only
async def mint_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "🖼 *Step 1/4 — Upload Image*\n\n"
        "Send the image you want to mint as an NFT.\n"
        "Supported: JPEG, PNG, GIF, WEBP",
        parse_mode="Markdown"
    )
    return WAITING_IMAGE


async def receive_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo or update.message.document
    if not photo:
        await update.message.reply_text("❌ Please send an image file.")
        return WAITING_IMAGE

    await update.message.reply_text("⏳ Uploading image to IPFS...")

    try:
        if update.message.photo:
            file = await update.message.photo[-1].get_file()
            ext = "jpg"
        else:
            file = await update.message.document.get_file()
            ext = update.message.document.file_name.split(".")[-1]

        file_bytes = await file.download_as_bytearray()
        ipfs_image_url = await upload_to_ipfs(bytes(file_bytes), f"nft.{ext}")
        context.user_data["image_url"] = ipfs_image_url
        context.user_data["image_bytes"] = bytes(file_bytes)
        context.user_data["image_ext"] = ext

        await update.message.reply_text(
            f"✅ Image uploaded!\n`{ipfs_image_url}`\n\n"
            "📝 *Step 2/4 — NFT Name*\n\nEnter the name for your NFT:",
            parse_mode="Markdown"
        )
        return WAITING_NAME
    except Exception as e:
        await update.message.reply_text(f"❌ Upload failed: {e}")
        return WAITING_IMAGE


async def receive_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip()
    if not name or len(name) > 100:
        await update.message.reply_text("❌ Name must be 1–100 characters.")
        return WAITING_NAME
    context.user_data["nft_name"] = name
    await update.message.reply_text(
        "📝 *Step 3/4 — Description*\n\nEnter a description for your NFT:",
        parse_mode="Markdown"
    )
    return WAITING_DESCRIPTION


async def receive_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    desc = update.message.text.strip()
    context.user_data["nft_description"] = desc
    await update.message.reply_text(
        "💸 *Step 4/4 — Royalty*\n\n"
        "Enter royalty percentage (0–25). Example: `5` for 5%\n"
        "Enter `0` for no royalty.",
        parse_mode="Markdown"
    )
    return WAITING_ROYALTY


async def receive_royalty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        royalty = int(update.message.text.strip())
        if not 0 <= royalty <= 25:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Enter a number between 0 and 25.")
        return WAITING_ROYALTY

    context.user_data["royalty"] = royalty
    d = context.user_data

    keyboard = [
        [InlineKeyboardButton("✅ Mint NFT", callback_data="confirm_mint")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel_mint")]
    ]
    await update.message.reply_text(
        f"📋 *Confirm NFT Details*\n\n"
        f"🏷 Name: `{d['nft_name']}`\n"
        f"📝 Description: {d['nft_description']}\n"
        f"🖼 Image: [IPFS]({d['image_url']})\n"
        f"💸 Royalty: {royalty}%\n\n"
        f"Proceed with minting?",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return CONFIRM_MINT


async def confirm_mint_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel_mint":
        await query.edit_message_text("❌ Minting cancelled.")
        return ConversationHandler.END

    await query.edit_message_text("⏳ Uploading metadata to IPFS...")

    try:
        d = context.user_data
        metadata = {
            "name": d["nft_name"],
            "description": d["nft_description"],
            "image": d["image_url"],
            "attributes": []
        }
        metadata_url = await upload_metadata(metadata)

        await query.message.reply_text("⛏ Minting NFT on TON blockchain...")

        wallet = TONWallet()
        result = await mint_nft(
            wallet=wallet,
            metadata_url=metadata_url,
            royalty_percent=d["royalty"]
        )

        context.user_data["last_nft_address"] = result["nft_address"]
        context.user_data["last_metadata_url"] = metadata_url

        await query.message.reply_text(
            f"🎉 *NFT Minted Successfully!*\n\n"
            f"NFT Address: `{result['nft_address']}`\n"
            f"Tx Hash: `{result['tx_hash']}`\n"
            f"Metadata: [View]({metadata_url})\n\n"
            f"Use /bulksend to airdrop this NFT to multiple addresses.",
            parse_mode="Markdown"
        )
    except Exception as e:
        await query.message.reply_text(f"❌ Minting failed: {e}")

    return ConversationHandler.END


# ─── /bulksend flow ──────────────────────────────────────────────────────────

@admin_only
async def bulksend_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nft_address = context.user_data.get("last_nft_address")
    if not nft_address:
        await update.message.reply_text(
            "❌ No NFT minted yet. Use /mint first."
        )
        return ConversationHandler.END

    await update.message.reply_text(
        f"📤 *Bulk Send NFT*\n\n"
        f"NFT: `{nft_address}`\n\n"
        f"Send one TON wallet address per line.\n"
        f"Example:\n"
        f"`EQD4FPq-PRDieyQKkizFTRtSDyucUIqrj0v_zXJmqaDp6986`\n"
        f"`UQBWzktrtz3woJ7IaFvnxGbKHEBFEDFDf0GNcKHjXHgbOsJj`\n\n"
        f"Send your list now:",
        parse_mode="Markdown"
    )
    return WAITING_BULK_ADDRESSES


async def receive_bulk_addresses(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text.strip()
    addresses = [line.strip() for line in raw.splitlines() if line.strip()]

    if not addresses:
        await update.message.reply_text("❌ No addresses found. Try again.")
        return WAITING_BULK_ADDRESSES

    if len(addresses) > 100:
        await update.message.reply_text("❌ Max 100 addresses per batch.")
        return WAITING_BULK_ADDRESSES

    nft_address = context.user_data["last_nft_address"]
    await update.message.reply_text(
        f"⏳ Sending NFT to {len(addresses)} addresses...\n"
        f"This may take a while. I'll update you on progress."
    )

    wallet = TONWallet()
    success, failed = [], []

    for i, addr in enumerate(addresses, 1):
        try:
            await send_nft(wallet=wallet, nft_address=nft_address, recipient=addr)
            success.append(addr)
            if i % 5 == 0:
                await update.message.reply_text(
                    f"📊 Progress: {i}/{len(addresses)} sent..."
                )
            await asyncio.sleep(3)  # Rate limit between sends
        except Exception as e:
            failed.append(f"{addr} — {e}")

    report = (
        f"✅ *Bulk Send Complete!*\n\n"
        f"Sent: {len(success)}/{len(addresses)}\n"
        f"Failed: {len(failed)}\n"
    )
    if failed:
        report += "\n*Failed addresses:*\n" + "\n".join(f"`{f}`" for f in failed[:10])
        if len(failed) > 10:
            report += f"\n...and {len(failed)-10} more"

    await update.message.reply_text(report, parse_mode="Markdown")
    return ConversationHandler.END


# ─── /status ─────────────────────────────────────────────────────────────────

@admin_only
async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nft = context.user_data.get("last_nft_address", "None")
    meta = context.user_data.get("last_metadata_url", "None")
    await update.message.reply_text(
        f"📊 *Last Operation*\n\n"
        f"NFT Address: `{nft}`\n"
        f"Metadata: {meta}",
        parse_mode="Markdown"
    )


# ─── /cancel ─────────────────────────────────────────────────────────────────

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Operation cancelled.")
    return ConversationHandler.END


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    mint_conv = ConversationHandler(
        entry_points=[CommandHandler("mint", mint_start)],
        states={
            WAITING_IMAGE: [
                MessageHandler(filters.PHOTO | filters.Document.IMAGE, receive_image)
            ],
            WAITING_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_name)],
            WAITING_DESCRIPTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_description)],
            WAITING_ROYALTY: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_royalty)],
            CONFIRM_MINT: [CallbackQueryHandler(confirm_mint_callback)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    bulk_conv = ConversationHandler(
        entry_points=[CommandHandler("bulksend", bulksend_start)],
        states={
            WAITING_BULK_ADDRESSES: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_bulk_addresses)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("wallet", wallet_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(mint_conv)
    app.add_handler(bulk_conv)

    logger.info("Bot started...")
    app.run_polling()


if __name__ == "__main__":
    main()
