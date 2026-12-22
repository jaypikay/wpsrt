"""Key names for the external key handler (sxiv naming)."""

from __future__ import annotations

from imgui_bundle import imgui

NAMEABLE_KEYS: tuple[imgui.Key, ...] = tuple(
    key
    for key in imgui.Key
    if len(key.name) == 1
    and key.name.isalpha()
    or (key.name.startswith("_") and key.name[1:].isdigit())
)
"""Letters and digits, the keys a handler can be bound to."""


def key_name(key: imgui.Key, ctrl: bool, shift: bool) -> str | None:
    """Names a key press the way sxiv does.

    Examples: ``a`` -> ``"a"``, Shift+a -> ``"A"``, Ctrl+c -> ``"C-c"``.

    Returns:
        The name, or None for keys a handler cannot be bound to.
    """
    if key not in NAMEABLE_KEYS:
        return None

    char = key.name.lstrip("_")
    if shift:
        char = char.upper()
    return f"C-{char}" if ctrl else char
