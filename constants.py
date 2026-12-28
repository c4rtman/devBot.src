"""Static constants shared across devBot: colours, emojis, asset paths, OAuth URLs."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"

FONT_DISPLAY = ASSETS_DIR / "fonts" / "BurbankBigRegularBlack.otf"


class Color:
    """Embed colours. ``PORTAL`` is the accent pulled from the devBot profile picture."""

    RED = 0xFA4459
    ORANGE = 0xF8602C
    YELLOW = 0xFADC44
    GREEN = 0x04D46C
    BLUE = 0x44A8FA
    PINK = 0xF37FFE
    GRAY = 0x2F3136
    # Palette sampled from assets/devbot/pfp.jpg (cream background, pale blue hair, teal tee).
    # PORTAL is the accent extracted from that PFP at runtime (#EAD7A7) and used for /login.
    CREAM = 0xF8E3B1
    PORTAL = 0xEAD7A7
    TEAL = 0x8FC4BE
    DEEP = 0x5E8C99


class Emojis:
    """Custom devBot emojis, uploaded to the support guild by ``/dev upload-emojis``.

    ``refresh_from_guild`` swaps the hard-coded fallbacks for live guild emojis
    when they exist, so the bot keeps working before the upload is run.
    """

    CHECK = "<a:DV_Approve:1586790565180350718>"
    CROSS = "<a:DV_Deny:1586790506678194419>"
    LOADING = "<a:DV_Loading:1586160561165566042>"
    WARNING = "<:DV_Warning:1586790229975765022>"
    INFO = "💠"
    REPLY = "↳"

    @classmethod
    def refresh_from_guild(cls, emojis) -> None:
        wanted = {
            "DV_Approve": "CHECK",
            "DV_Deny": "CROSS",
            "DV_Loading": "LOADING",
            "DV_Warning": "WARNING",
        }
        for emoji in emojis:
            attr = wanted.get(emoji.name)
            if attr:
                setattr(cls, attr, str(emoji))


# Emoji descriptors used when uploading custom emojis to the support guild.
CUSTOM_EMOJIS: tuple[tuple[str, str, bool], ...] = (
    # (emoji name, source emoji ID, animated)
    ("DV_Approve", "1586790565180350718", True),
    ("DV_Deny", "1586790506678194419", True),
    ("DV_Loading", "1586160561165566042", True),
    ("DV_Warning", "1586790229975765022", False),
)


class Assets:
    AUTH_CODE = ASSETS_DIR / "authCode.png"
    CROWN = ASSETS_DIR / "fortniteCrown.png"
    XP = ASSETS_DIR / "fortniteXp.png"
    SURVIVORS = ASSETS_DIR / "survivors.png"
    BACKGROUND = ASSETS_DIR / "images" / "background.png"
    PFP = ASSETS_DIR / "devbot" / "pfp.jpg"


# Stat / achievement iconography. The stock Koex custom emojis do not exist in
# the devBot guild, so clean unicode glyphs are used instead of dead emoji IDs.
RESEARCH_ICONS: dict[str, str] = {
    "fortitude": "🛡️",
    "offense": "⚔️",
    "resistance": "🧱",
    "technology": "🔬",
}

ACHIEVEMENT_ICONS: dict[str, str] = {
    "Quest:achievement_playwithothers": "🤝",
    "Quest:achievement_savesurvivors": "👼",
    "Quest:achievement_loottreasurechests": "💰",
    "Quest:achievement_destroygnomes": "🧙",
    "Quest:achievement_killmistmonsters": "👹",
    "Quest:achievement_buildstructures": "🔨",
    "Quest:achievement_explorezones": "🧭",
}

OUTPOST_NAMES: dict[str, str] = {
    "Outpost:outpostcore_pve_01": "Stonewood",
    "Outpost:outpostcore_pve_02": "Plankerton",
    "Outpost:outpostcore_pve_03": "Canny Valley",
    "Outpost:outpostcore_pve_04": "Twine Peaks",
}

CURRENCY_TYPES: dict[str, str] = {
    "Currency:MtxComplimentary": "Epic Games & Refunds",
    "Currency:MtxGiveaway": "Battle Pass & Challenges",
    "Currency:MtxPurchased": "Purchased",
}

RESOURCE_NAMES: dict[str, str] = {
    "AccountResource:people": "People",
    "AccountResource:heroxp": "Hero XP",
    "AccountResource:schematicxp": "Schematic XP",
    "AccountResource:survivorxp": "Survivor XP",
    "AccountResource:personnelxp": "Training Manuals",
    "AccountResource:reagent": "RE-Perk",
    "AccountResource:reagent_alteration": "Re-Perk",
    "AccountResource:reagent_alteration_upgrade": "FIRE UP!",
    "AccountResource:reagent_alteration_down": "RE-PERK!",
    "AccountResource:reagent_c_t01": "Drops of Rain",
    "AccountResource:reagent_c_t02": "Eyes of the Storm",
    "AccountResource:reagent_c_t03": "Shards of the Storm",
    "AccountResource:reagent_c_t04": "Lightning in a Bottle",
    "AccountResource:reagent_people": "People",
    "AccountResource:reagent_weapons": "Weapon Designs",
    "AccountResource:reagent_traps": "Trap Designs",
    "AccountResource:eventcurrency_scaling": "Gold",
    "AccountResource:eventcurrency_adventure": "Gold",
    "AccountResource:voucher_basicpack": "Mini Llama Vouchers",
    "AccountResource:voucher_cardpack_bronze": "Upgrade Llama Vouchers",
    "AccountResource:voucher_cardpack_silver": "Choice Llama Vouchers",
    "AccountResource:voucher_custom": "Custom Voucher",
    "AccountResource:currency_xrayllama": "X-Ray Tickets",
    "AccountResource:currency_mtxswap": "V-Bucks",
}

BANNER_ICON_URL = "https://fortnite-api.com/images/banners/{banner_id}/smallicon.png"

# The Epic Games OAuth client used for login. Overridden at runtime by EPIC_CLIENT_ID.
DEFAULT_EPIC_CLIENT_ID = "ec684b8c687f479fadea3cb2ad83f5c6"
OAUTH_REDIRECT = "https://www.epicgames.com/id/api/redirect?clientId={client_id}&responseType=code%0A"


def oauth_login_url(client_id: str) -> str:
    """Direct login URL that hands the user an authorization code for ``client_id``."""
    return "https://www.epicgames.com/id/login?redirectUrl=" + quote(
        f"https://www.epicgames.com/id/api/redirect?clientId={client_id}&responseType=code\n",
        safe="",
    )


def oauth_switch_url(client_id: str) -> str:
    """Same as :func:`oauth_login_url` but forces the Epic account picker."""
    return oauth_login_url(client_id) + "&prompt=login"
