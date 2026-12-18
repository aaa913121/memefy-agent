"""Host rendering profiles for desktop, mobile, and chat clients."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HostProfile:
    """Rendering capabilities and display size ceilings for a target host."""

    name: str
    display_max_width: int | None
    display_max_height: int | None
    supports_card: bool
    attachment_syntax: str
    mobile_friendly: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize host profile into a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "display_max_width": self.display_max_width,
            "display_max_height": self.display_max_height,
            "supports_card": self.supports_card,
            "attachment_syntax": self.attachment_syntax,
            "mobile_friendly": self.mobile_friendly,
        }


HOST_PROFILES: dict[str, HostProfile] = {
    "orca": HostProfile(
        name="orca",
        display_max_width=340,
        display_max_height=260,
        supports_card=True,
        attachment_syntax="orca-visual",
        mobile_friendly=False,
    ),
    "muse": HostProfile(
        name="muse",
        display_max_width=240,
        display_max_height=180,
        supports_card=True,
        attachment_syntax="muse-attachment",
        mobile_friendly=True,
    ),
    "grok": HostProfile(
        name="grok",
        display_max_width=280,
        display_max_height=220,
        supports_card=False,
        attachment_syntax="markdown",
        mobile_friendly=True,
    ),
    "markdown": HostProfile(
        name="markdown",
        display_max_width=360,
        display_max_height=280,
        supports_card=False,
        attachment_syntax="markdown",
        mobile_friendly=False,
    ),
    "terminal": HostProfile(
        name="terminal",
        display_max_width=None,
        display_max_height=None,
        supports_card=False,
        attachment_syntax="terminal",
        mobile_friendly=False,
    ),
}

ALLOWED_HOSTS: tuple[str, ...] = ("auto", "orca", "markdown", "terminal", "muse", "grok")

SIZE_PRESETS: dict[str, tuple[int, int]] = {
    "small": (200, 150),
    "medium": (240, 180),
    "large": (360, 280),
}
ALLOWED_SIZES: tuple[str, ...] = ("small", "medium", "large")


def get_host_profile(host: str) -> HostProfile:
    """Return the HostProfile for host (defaults to markdown if unknown)."""
    key = host.strip().lower() if isinstance(host, str) else ""
    return HOST_PROFILES.get(key, HOST_PROFILES["markdown"])


def resolve_display_bounds(
    profile: HostProfile,
    *,
    size: str | None = None,
    max_width: int | None = None,
) -> tuple[int | None, int | None]:
    """Resolve effective (display_max_width, display_max_height) with optional overrides."""
    width = profile.display_max_width
    height = profile.display_max_height
    if isinstance(size, str) and size.strip().lower() in SIZE_PRESETS:
        width, height = SIZE_PRESETS[size.strip().lower()]
    if max_width is not None and max_width > 0:
        width = int(max_width)
        if height is not None or profile.mobile_friendly or profile.supports_card:
            height = max(1, round(width * 3 / 4))
    return width, height
