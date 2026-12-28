"""Expected, user-facing errors. Every ``BotError`` renders as a friendly embed."""

from __future__ import annotations

from discord import app_commands

from .constants import Color


class BotError(app_commands.AppCommandError):
    """An expected problem with a friendly explanation."""

    title = "Something's not right"
    message = "That didn't work."
    color = Color.ORANGE

    def __init__(self, message: str | None = None, *, title: str | None = None) -> None:
        if message is not None:
            self.message = message
        if title is not None:
            self.title = title
        super().__init__(self.message)


class EpicConfigError(BotError):
    title = "Epic login is not configured"
    message = "The bot operator must configure an approved Epic OAuth client first."


class NotLoggedInError(BotError):
    title = "Not Logged In"
    message = "Link your Epic Games account with `/login` first."


class AuthCodeExpiredError(BotError):
    title = "Login Expired"
    message = (
        "Epic Games no longer accepts your saved login. This can happen after a password "
        "change or a security sign-out. Run `/login` to link the account again."
    )


class InvalidAuthCodeError(AuthCodeExpiredError):
    title = "Code Expired"
    message = (
        "That authorization code is expired, already used or wrong. "
        "Codes only last a few minutes, so get a new one with `/login`."
    )


class AlreadyLoggedInError(BotError):
    title = "Already Logged In"
    message = "That account is already linked and working."


class NotWhitelistedError(BotError):
    title = "Not Whitelisted"
    message = "You're not on the whitelist, so you can't use devBot right now."
    color = Color.RED


class NotDeveloperError(BotError):
    title = "Developer Only"
    message = "Only the bot developer can use this."
    color = Color.RED


class AccountLimitError(BotError):
    title = "Account Limit"
    message = "You've reached the saved account limit. Remove one with `/logout`."


class NotInPartyError(BotError):
    title = "No Party"
    message = "You're not in a party. Open Fortnite and try again."


class CosmeticNotFoundError(BotError):
    title = "Cosmetic Not Found"
    message = "No Battle Royale cosmetic matches that name."


class PlaylistNotFoundError(BotError):
    title = "Playlist Not Found"
    message = "No playlist matches that name."


class McpOperationError(BotError):
    title = "MCP Operation Problem"
    message = "Epic did not complete that MCP operation."


class InvalidPayloadError(McpOperationError):
    title = "Invalid Payload"
    message = "The payload must be a JSON object."


class ProfileUnavailableError(BotError):
    title = "Profile unavailable"
    message = "Epic did not return a complete profile snapshot. Try again later."


class RepositoryError(BotError):
    title = "Repository monitoring"
    message = "Enter a public GitHub repository URL or owner/repository."


class UnknownEndpointError(BotError):
    title = "Unknown Endpoint"
    message = "Pick an endpoint from the autocomplete list."


class NotInHomebaseError(BotError):
    title = "Not In A Homebase"
    message = (
        "You're not in a homebase right now. Load into a **friend's** homebase, "
        "join, and run `/dupe` again."
    )


class AlreadyWhitelistedError(BotError):
    title = "Already Whitelisted"
    message = "That user is already on the whitelist."


# Epic error codes → (title, friendly explanation). Used by the global error handler.
EPIC_ERRORS: dict[str, tuple[str, str]] = {
    "invalid_client": (
        "OAuth configuration rejected",
        "Epic rejected the configured client. Contact the bot administrator.",
    ),
    "unsupported_grant_type": (
        "Login grant unavailable",
        "The configured client does not support this login flow. Contact the administrator.",
    ),
    "unauthorized_client": (
        "OAuth permission missing",
        "The configured client is not authorized for this request.",
    ),
    "invalid_grant": (
        "Login rejected",
        "The authorization has expired or was already used. Start a new login.",
    ),
    "invalid_response": (
        "Unexpected response",
        "The service returned an unexpected response. Try again later.",
    ),
    "invalid_oauth_response": (
        "Unexpected login response",
        "Epic did not return the expected login data.",
    ),
    "invalid_device_response": (
        "Login could not be saved",
        "Epic did not return the expected device data.",
    ),
    "network_error": ("Service unavailable", "The service could not be reached. Try again later."),
    "operation_not_found": ("Unknown Operation", "Epic has no operation with that name."),
    "operation_forbidden": (
        "Operation Forbidden",
        "This login isn't allowed to run that operation.",
    ),
    "profile_not_found": ("Profile Not Found", "That profile doesn't exist on your account."),
    "invalid_payload": ("Invalid Payload", "Epic rejected the data sent with the operation."),
    "json_mapping_error": (
        "Invalid Payload",
        "Epic couldn't read the data sent with the operation.",
    ),
    "validation_failed": ("Invalid Payload", "A value in the request wasn't accepted."),
    "missing_permission": ("Missing Permission", "Your login doesn't have permission for this."),
    "throttled": ("Slow Down", "Epic is rate limiting requests. Wait a minute and retry."),
    "account_not_found": ("Player Not Found", "No Epic account matches that name."),
    "corrective_action_required": (
        "Action Needed",
        "Sign in on epicgames.com and accept any pending prompts, then retry.",
    ),
}

# Longest-prefix fallbacks for error codes that carry a path suffix.
EPIC_ERROR_PREFIXES: dict[str, str] = {
    "errors.com.epicgames.common.throttling": "throttled",
    "errors.com.epicgames.common.oauth.invalid_grant": "invalid_grant",
    "errors.com.epicgames.account.invalid_account_credentials": "invalid_grant",
    "errors.com.epicgames.friends.": "network_error",
    "errors.com.epicgames.social.party.": "network_error",
}


def lookup_epic_error(code: str | None) -> tuple[str, str] | None:
    """Map an Epic ``errorCode`` to a friendly ``(title, message)`` pair."""
    if not code:
        return None
    key = code.rsplit(".", 1)[-1]
    if key in EPIC_ERRORS:
        return EPIC_ERRORS[key]
    for prefix, mapped in EPIC_ERROR_PREFIXES.items():
        if code.startswith(prefix):
            return EPIC_ERRORS[mapped]
    return None
