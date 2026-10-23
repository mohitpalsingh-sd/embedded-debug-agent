"""Session intake: optional user context, and the claimed-image check against what the board reports."""
from __future__ import annotations

from agent.schemas import PolicyFlags, SessionContext


def build_context(
    symptom: str | None = None,
    suspected_cause: str | None = None,
    image_claimed: str | None = None,
    image_good: str | None = None,
    build_tree: str | None = None,
    platform: str = "unknown",
    offline: bool = False,
    privacy: bool = False,
) -> SessionContext:
    return SessionContext(
        symptom=symptom,
        suspected_cause=suspected_cause,
        image_claimed=image_claimed,
        image_good=image_good,
        build_tree=build_tree,
        platform=platform,
        policy=PolicyFlags(online=not offline, privacy_restricted=privacy),
    )


def check_image_identity(ctx: SessionContext, kernel_banner: str | None) -> str | None:
    """A claimed image that does not match the banner is a finding, not a formality."""
    if not ctx.image_claimed:
        return None
    if not kernel_banner:
        return "Claimed image could not be verified: no Linux version banner in the log."
    if ctx.image_claimed in kernel_banner or kernel_banner in ctx.image_claimed:
        return None
    return (f"MISMATCH: user says image '{ctx.image_claimed}' is flashed, but the board booted kernel "
            f"'{kernel_banner}'. Check the A/B slot and whether the flash completed before trusting any other hypothesis.")
