"""Conservative advance estimates for the bundled legal SVG layouts."""

import unicodedata


def char_width(char):
    if unicodedata.east_asian_width(char) in ("W", "F", "A"):
        return 1.0
    if char in "W@%":
        return 1.12
    if char in "mw":
        return 0.95
    if char in " 0123456789.,:;/-":
        return 0.7
    if char.isascii() and char.islower():
        return 0.8
    return 1.0


def text_width(value, font_size):
    return sum(char_width(char) for char in value) * font_size
