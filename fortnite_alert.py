"""Send a Telegram message when Naruto outfits are in the Fortnite shop."""

import argparse
import getpass
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SHOP_FEED = "https://fortnite-api.com/v2/shop?language=en"
# responseFlags=4 asks fortnite-api.com to include each cosmetic's shopHistory.
COSMETIC_FEED = "https://fortnite-api.com/v2/cosmetics/br/{}?language=en&responseFlags=4"
OFFICIAL_SHOP = "https://www.fortnite.com/item-shop"
NARUTO_OUTFIT_IDS = {
    "CID_A_261_Athena_Commando_M_Headband",
    "CID_A_262_Athena_Commando_M_HeadbandK",
    "CID_A_263_Athena_Commando_M_HeadbandS",
    "CID_A_264_Athena_Commando_F_HeadbandS",
    "CID_A_432_Athena_Commando_M_Ensemble",
    "CID_A_433_Athena_Commando_M_EnsembleSnake",
    "CID_A_434_Athena_Commando_M_EnsembleMaroon",
    "CID_A_435_Athena_Commando_F_Ensemble",
}


class AlertError(Exception):
    """An error safe to print without exposing the Telegram token."""


def request_json(url, service, payload=None, *, timeout=20):
    request = Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"User-Agent": "FortniteNarutoAlert/1.0", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        raise AlertError(f"{service} returned HTTP {error.code}.") from None
    except (URLError, OSError):
        raise AlertError(f"Could not reach {service}.") from None
    except (ValueError, UnicodeError):
        raise AlertError(f"{service} returned invalid JSON.") from None


def telegram_request(token, method, payload, *, timeout=20):
    response = request_json(
        f"https://api.telegram.org/bot{token}/{method}",
        f"Telegram {method}",
        payload,
        timeout=timeout,
    )
    if not isinstance(response, dict) or response.get("ok") is not True or "result" not in response:
        raise AlertError(f"Telegram could not complete {method}.")
    return response["result"]


def telegram_token(*, prompt=False):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token and prompt:
        if not sys.stdin.isatty():
            raise AlertError("Run --pair in a terminal or set TELEGRAM_BOT_TOKEN.")
        token = getpass.getpass("BotFather token: ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise AlertError("Set TELEGRAM_BOT_TOKEN to your BotFather token.")
    return token


def pair_chat(token):
    bot = telegram_request(token, "getMe", {})
    code = secrets.token_urlsafe(24)
    print(f"Open this private link and press Start within five minutes:\nhttps://t.me/{bot['username']}?start={code}", flush=True)
    offset = 0
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        updates = telegram_request(token, "getUpdates", {
            "offset": offset,
            "timeout": 15,
            "allowed_updates": ["message"],
        }, timeout=25)
        for update in updates:
            offset = max(offset, update["update_id"] + 1)
            message = update.get("message", {})
            chat = message.get("chat", {})
            if (
                chat.get("type") == "private"
                and message.get("from", {}).get("is_bot") is False
                and message.get("text") == f"/start {code}"
                and isinstance(chat.get("id"), int)
            ):
                return chat["id"]
    raise AlertError("Pairing timed out. Run --pair again for a fresh link.")


def shop_items(entry):
    return entry.get("brItems") or []


def is_outfit(item):
    return (item.get("type") or {}).get("value") == "outfit"


def load_shop():
    response = request_json(SHOP_FEED, "Fortnite shop feed")
    shop = response.get("data") if isinstance(response, dict) else None
    entries = shop.get("entries") if isinstance(shop, dict) else None
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict) and isinstance(shop_items(entry), list)
        and all(isinstance(item, dict) for item in shop_items(entry))
        for entry in entries
    ) or not any(is_outfit(item) for entry in entries for item in shop_items(entry)):
        raise AlertError("The shop feed did not contain the expected outfit data.")
    try:
        rotation = datetime.fromisoformat(shop["date"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        raise AlertError("The shop feed did not contain a valid rotation date.") from None
    if rotation.tzinfo is None or rotation.astimezone(timezone.utc).date() != datetime.now(timezone.utc).date():
        raise AlertError("The shop feed did not contain the current UTC rotation. Retry after the refresh.")
    return rotation.astimezone(timezone.utc).date(), entries


def naruto_offers(entries):
    offers = {}
    for entry in entries:
        names = [
            item["name"] for item in shop_items(entry)
            if item.get("id") in NARUTO_OUTFIT_IDS
            or (is_outfit(item) and (item.get("set") or {}).get("value") == "Naruto")
        ]
        if not names:
            continue
        name = ", ".join(names)
        bundle = (entry.get("bundle") or {}).get("name")
        if bundle:
            name = f"{bundle} ({name})"
        price = entry.get("finalPrice")
        line = f"{name} — {price:,} V-Bucks" if isinstance(price, int) else name
        offers[line] = None
    return list(offers)


def last_seen_lines(rotation):
    """One line per Naruto outfit with the last shop date before today's rotation."""
    seen = {}
    for outfit_id in sorted(NARUTO_OUTFIT_IDS):
        try:
            data = request_json(COSMETIC_FEED.format(outfit_id), "Fortnite cosmetics feed").get("data") or {}
        except (AlertError, AttributeError):
            continue
        dates = []
        for value in data.get("shopHistory") or []:
            try:
                day = datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
            except ValueError:
                continue
            if day < rotation:
                dates.append(day)
        name = data.get("name") or outfit_id
        if dates:
            last = max(dates)
            seen[name] = f"• {name} — {last:%d %b %Y} ({(rotation - last).days} days ago)"
        else:
            seen[name] = f"• {name} — no earlier shop date found"
    if not seen:
        return ["Last shop dates are unavailable right now."]
    return ["Last time in the shop (before today)", *seen.values()]


def featured_sections(entries):
    sections = {}
    for entry in entries:
        layout = entry.get("layout") or {}
        name = (layout.get("name") or "").strip()
        if not name or "best sellers" in name.lower():
            continue
        for item in shop_items(entry):
            kind = (item.get("type") or {}).get("value")
            if kind in {"outfit", "sidekick"}:
                rank, items = sections.setdefault(name, (layout.get("rank") or 0, {}))
                item_name = item["name"] + (" (sidekick)" if kind == "sidekick" else "")
                items[item_name] = None
    featured = sorted(sections, key=lambda name: sections[name][0], reverse=True)[:3]
    return [f"• {name} — {', '.join(list(sections[name][1])[:5])}" for name in featured]


def test_message(rotation, entries, matches):
    naruto = ["Naruto outfits are in the shop.", *matches] if matches else ["Naruto outfits are currently out of rotation."]
    return "\n".join([
        f"Fortnite Item Shop test | {rotation} (UTC)",
        "",
        *naruto,
        "",
        *last_seen_lines(rotation),
        "",
        "Featured outfit lines",
        *featured_sections(entries),
        "",
        OFFICIAL_SHOP,
    ])


def send_message(token, chat_id, text):
    # Telegram permits up to 4096 characters per text message.
    if len(text) > 3900:
        text = text[:3850].rsplit("\n", 1)[0] + f"\n…\n{OFFICIAL_SHOP}"
    telegram_request(token, "sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "link_preview_options": {"is_disabled": True},
    })


def run_check(token, chat_id, *, test=False):
    rotation, entries = load_shop()
    matches = naruto_offers(entries)

    if test:
        text = test_message(rotation, entries, matches)
        send_message(token, chat_id, text)
        print(text, "", "Current shop test message sent.", sep="\n")
    elif matches:
        body = "\n".join([
            f"Naruto is in the Fortnite Item Shop today ({rotation} UTC)!", "", *matches, "",
            *last_seen_lines(rotation), "", OFFICIAL_SHOP,
        ])
        send_message(token, chat_id, body)
        print("Naruto found. Telegram message sent.")
    else:
        print(f"No Naruto outfits in the {rotation} shop. No message sent.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pair", action="store_true", help="Pair with a private Telegram chat and print its ID.")
    mode.add_argument("--preview", action="store_true", help="Print the current shop summary.")
    mode.add_argument("--test", action="store_true", help="Send a current shop summary to Telegram.")
    args = parser.parse_args()

    try:
        if args.preview:
            rotation, entries = load_shop()
            print(test_message(rotation, entries, naruto_offers(entries)))
        elif args.pair:
            chat_id = pair_chat(telegram_token(prompt=True))
            print(f"Pairing complete. TELEGRAM_CHAT_ID={chat_id}")
        else:
            token = telegram_token()
            chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
            if not re.fullmatch(r"[1-9][0-9]*", chat_id):
                raise AlertError("Set TELEGRAM_CHAT_ID to the private chat ID from --pair.")
            run_check(token, int(chat_id), test=args.test)
    except (AlertError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
