#!/usr/bin/env python3
"""CLI wrapper for the stable :mod:`pdf_ocr` module."""

from pdf_ocr import *  # noqa: F401,F403
from pdf_ocr import _split_quality_keywords  # noqa: F401


if __name__ == "__main__":
    main()
