from colorthief import ColorThief


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02X}{g:02X}{b:02X}"


def extract_top_colors(image_path: str, count: int = 3) -> list[str]:
    """Return up to *count* dominant colors as HEX strings (e.g. ['#FF5733', ...])."""
    try:
        ct = ColorThief(image_path)
        palette = ct.get_palette(color_count=count + 1, quality=10)
        return [rgb_to_hex(*c) for c in palette[:count]]
    except Exception:
        return []
