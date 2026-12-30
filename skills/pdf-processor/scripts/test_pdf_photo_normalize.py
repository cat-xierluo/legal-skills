#!/usr/bin/env python3
"""Regression tests for photographed document normalization."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import fitz
import cv2
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).parent


def load_module():
    spec = importlib.util.spec_from_file_location(
        "pdf_photo_normalize",
        SCRIPT_DIR / "pdf-photo-normalize.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load pdf-photo-normalize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


photo_normalize = load_module()


def make_document_photo(
    background: str = "steelblue",
    shadow: bool = False,
) -> Image.Image:
    image = Image.new("RGB", (900, 1200), background)
    draw = ImageDraw.Draw(image)
    draw.polygon(((170, 120), (800, 180), (740, 1080), (110, 1010)), fill="white")
    document = ImageDraw.Draw(image)
    for offset, y in enumerate((300, 370, 440, 510)):
        document.rectangle((240, y + offset * 4, 660, y + 22 + offset * 4), fill="black")
    if shadow:
        shadow_array = np.asarray(image).astype(np.int16)
        gradient = np.linspace(-170, 0, num=image.width, dtype=np.int16)
        shadow_array += gradient[None, :, None]
        image = Image.fromarray(np.clip(shadow_array, 0, 255).astype(np.uint8))
    return image


def make_wood_desk_photo(seed: int = 3) -> Image.Image:
    """A bright page on glossy dark red-brown wood with specular patches and shadow.

    Varnished wood reflects a lamp as broad, high-contrast patches: dark red between
    the reflections, near-white inside them. Those patches are dark enough and locally
    contrasty enough to look like ink to a grayscale detector, but they are saturated
    red rather than neutral black.
    """
    rng = np.random.default_rng(seed)
    height, width = 1200, 900
    fine = cv2.GaussianBlur(rng.normal(0.0, 1.0, size=(height, width)), (3, 3), 0)
    fine = (fine - fine.min()) / max(1e-6, float(np.ptp(fine)))
    patches = np.zeros((height, width), dtype=np.float32)
    for _ in range(9):
        cx, cy = rng.uniform(0, width), rng.uniform(0, height)
        rx, ry = rng.uniform(60, 160), rng.uniform(40, 120)
        patches += np.exp(-(((np.arange(width)[None, :] - cx) / rx) ** 2
                            + ((np.arange(height)[:, None] - cy) / ry) ** 2))
    patches = np.clip(patches, 0, 1)
    shade = 0.45 + 0.25 * fine + 6.5 * patches
    base = np.array([96, 30, 20], dtype=np.float32)
    wood = np.clip(base[None, None, :] * shade[..., None], 0, 255).astype(np.uint8)
    image = Image.fromarray(wood)
    draw = ImageDraw.Draw(image)
    draw.polygon(((170, 120), (800, 180), (740, 1080), (110, 1010)), fill="white")
    for offset, y in enumerate((300, 370, 440, 510)):
        draw.rectangle((240, y + offset * 4, 660, y + 22 + offset * 4), fill="black")
    shadow_array = np.asarray(image).astype(np.int16)
    gradient = np.linspace(-90, 0, num=image.width, dtype=np.int16)
    shadow_array += gradient[None, :, None]
    return Image.fromarray(np.clip(shadow_array, 0, 255).astype(np.uint8))


def make_partial_document_photo() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 510, 45):
        draw.rectangle((410, top, 880, top + 18), fill="black")
    return image


def make_rotated_text_document_photo() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "white")
    draw = ImageDraw.Draw(image)
    draw.line((100, 105, 1100, 105), fill="black", width=3)
    for top in range(150, 691, 54):
        for left in range(110, 1031, 70):
            draw.rectangle((left, top, left + 44, top + 12), fill="black")
    draw.line((100, 735, 1100, 735), fill="black", width=3)
    return image.rotate(-3, resample=Image.Resampling.BICUBIC, fillcolor="white")


def make_conflicting_text_and_table_photo(
    text_angle: float = 1, table_angle: float = 3,
) -> Image.Image:
    image = Image.new("RGB", (1200, 800), "white")
    text_layer = Image.new("RGB", image.size, "white")
    text_draw = ImageDraw.Draw(text_layer)
    for top in range(120, 391, 44):
        for left in range(100, 1031, 62):
            text_draw.rectangle((left, top, left + 38, top + 11), fill="black")
    image.paste(
        text_layer.rotate(text_angle, resample=Image.Resampling.BICUBIC, fillcolor="white"),
        (0, 0),
    )

    draw = ImageDraw.Draw(image)
    slope = float(np.tan(np.radians(table_angle)))
    left_x, right_x = 250, 950
    for row in (450, 550, 650):
        draw.line(
            (left_x, row, right_x, row + slope * (right_x - left_x)),
            fill="black",
            width=3,
        )
    for center_x in (left_x, right_x):
        for top, bottom in ((465, 545), (555, 635)):
            draw.line(
                (
                    center_x + slope * (top - 550),
                    top,
                    center_x + slope * (bottom - 550),
                    bottom,
                ),
                fill="black",
                width=3,
            )
    return image


def make_two_column_text_photo(
    row_offset: int = 15, rotate: float = 0,
) -> Image.Image:
    """Two text blocks whose rows sit at different heights on the page."""
    image = Image.new("RGB", (1200, 900), "white")
    draw = ImageDraw.Draw(image)

    def glyph(left: int, top: int) -> None:
        draw.rectangle((left, top, left + 4, top + 14), fill="black")
        draw.rectangle((left, top, left + 16, top + 4), fill="black")

    for row in range(18):
        top = 120 + row * 40
        for left in range(90, 531, 62):
            glyph(left, top)
        for left in range(650, 1091, 62):
            glyph(left, top + row_offset)
    if rotate:
        image = image.rotate(rotate, resample=Image.Resampling.BICUBIC, fillcolor="white")
    return image


def make_overlapping_document_photo() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(120, 530, 50):
        draw.rectangle((620, top, 940, top + 20), fill="black")
    for top in (120, 170):
        draw.rectangle((80, top, 270, top + 20), fill="black")
    return image


def make_overlapping_document_photo_with_secondary_stamp() -> Image.Image:
    image = make_overlapping_document_photo()
    draw = ImageDraw.Draw(image)
    draw.ellipse((95, 220, 255, 380), outline=(190, 25, 25), width=14)
    return image


def make_document_photo_with_bottom_text() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 720, 45):
        draw.rectangle((410, top, 880, top + 18), fill="black")
    draw.rectangle((410, 780, 880, 790), fill="black")
    return image


def make_document_photo_with_ground_band() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 620, 45):
        draw.rectangle((410, top, 880, top + 18), fill="black")
    draw.rectangle((0, 770, 1200, 800), fill="black")
    return image


def make_partial_document_with_blank_table() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 430, 45):
        draw.rectangle((410, top, 880, top + 18), fill="black")
    draw.rectangle((360, 500, 940, 735), outline="black", width=3)
    for top in (555, 610, 665):
        draw.line((360, top, 940, top), fill="black", width=3)
    for left in (500, 640, 780):
        draw.line((left, 500, left, 735), fill="black", width=3)
    return image


def make_document_photo_with_wide_bottom_text() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 620, 45):
        draw.rectangle((240, top, 970, top + 18), fill="black")
    draw.rectangle((240, 780, 970, 793), fill="black")
    return image


def make_document_photo_with_stamp_near_overlapping_page() -> Image.Image:
    image = Image.new("RGB", (1200, 800), "steelblue")
    draw = ImageDraw.Draw(image)
    for top in range(150, 620, 50):
        draw.rectangle((150, top, 800, top + 20), fill="black")
    for top in (120, 170):
        draw.rectangle((900, top, 1100, top + 20), fill="black")
    draw.ellipse((820, 580, 980, 740), outline=(185, 35, 35), width=14)
    return image


def make_partial_document_photo_with_stamp() -> Image.Image:
    image = make_partial_document_photo()
    draw = ImageDraw.Draw(image)
    draw.ellipse((925, 540, 1075, 690), outline=(175, 30, 30), width=14)
    return image


def make_partial_document_photo_with_distant_stamp() -> Image.Image:
    image = make_partial_document_photo()
    draw = ImageDraw.Draw(image)
    draw.ellipse((80, 80, 250, 250), outline=(185, 30, 30), width=13)
    return image


def make_partial_document_photo_with_faded_stamp() -> Image.Image:
    image = make_partial_document_photo()
    draw = ImageDraw.Draw(image)
    draw.ellipse((80, 80, 250, 250), outline=(162, 72, 72), width=14)
    return image


def make_card_photo() -> tuple[Image.Image, np.ndarray]:
    size = (860, 1080)
    corners = np.float32([[105, 310], [755, 241], [803, 698], [88, 775]])
    card = Image.new("RGB", (640, 404), "#c3d3dc")
    draw = ImageDraw.Draw(card)
    draw.rectangle((410, 80, 580, 280), fill="#626873")
    for y in (70, 117, 163, 312):
        draw.rectangle((62, y, 350, y + 9), fill="#323b48")
    alpha = Image.new("L", card.size)
    ImageDraw.Draw(alpha).rounded_rectangle((0, 0, 639, 403), radius=25, fill=255)
    transform = cv2.getPerspectiveTransform(photo_normalize._image_corners(card.size), corners)
    projected = cv2.warpPerspective(np.array(card), transform, size)
    mask = cv2.warpPerspective(np.array(alpha), transform, size).astype(np.float32) / 255
    image = mask[:, :, None] * projected + (1 - mask[:, :, None]) * np.array((81, 48, 30))
    y, x = np.ogrid[:size[1], :size[0]]
    glare = np.exp(-(((x - 84) / 36) ** 2 + ((y - 553) / 90) ** 2))
    image = image * (1 - glare[:, :, None]) + 248 * glare[:, :, None]
    return Image.fromarray(image.astype(np.uint8)), corners


class PhotoNormalizeTest(unittest.TestCase):
    def test_id_card_perspective_uses_supported_edges_through_glare(self):
        photo, expected = make_card_photo()
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            photo.save(root / "card.png")
            output = root / "card.pdf"
            report = photo_normalize.normalize_photo_pdf(
                root / "card.png", output, document_type="id-card",
                page_size="original", rotation="0",
            )
            self.assertEqual(report["quad"]["source"], "id_card_edges")
            measured = np.asarray(report["quad"]["quad"])
            np.testing.assert_allclose(measured, expected, atol=7)
            self.assertEqual(report["illumination"]["status"], "id_card_original_color")
            with fitz.open(output) as document:
                self.assertAlmostEqual(document[0].rect.width * 25.4 / 72, 85.60, places=2)
                self.assertAlmostEqual(document[0].rect.height * 25.4 / 72, 53.98, places=2)
                raster = document[0].get_pixmap(dpi=150)
                self.assertLess(max(raster.pixel(2, 2)), 125)

    def test_id_card_falls_back_to_whole_photo_when_edge_is_outside_frame(self):
        photo, _ = make_card_photo()
        clipped = photo.crop((165, 0, photo.width, photo.height))
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            clipped.save(root / "card.png")
            report = photo_normalize.normalize_photo_pdf(
                root / "card.png", root / "card.pdf",
                document_type="id-card", page_size="original",
            )
        self.assertEqual(report["quad"]["source"], "full_image")
        self.assertEqual(report["rotation_reason"], "id_card_orientation_unverified:edges")
        self.assertEqual(report["output_size"], clipped.size)

    def test_id_card_rejects_two_indistinguishable_rectangles(self):
        photo = Image.new("RGB", (860, 1080), "#39241c")
        draw = ImageDraw.Draw(photo)
        draw.rounded_rectangle((110, 70, 750, 474), radius=25, fill="#c3d3dc")
        draw.rounded_rectangle((110, 580, 750, 984), radius=25, fill="#c3d3dc")
        self.assertIsNone(photo_normalize.detect_id_card_quad(photo))

    def test_id_card_rejects_an_interior_box_when_outer_edges_reach_the_frame(self):
        photo = Image.new("RGB", (860, 850), (65, 45, 35))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((-100, 200, 660, 680), fill=(195, 211, 220))
        draw.rectangle((100, 300, 550, 550), fill=(35, 36, 38))
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            photo.save(root / "clipped.png")
            report = photo_normalize.normalize_photo_pdf(
                root / "clipped.png", root / "clipped.pdf",
                document_type="id-card", page_size="original",
            )
        self.assertEqual(report["quad"]["source"], "full_image")
        self.assertEqual(report["output_size"], photo.size)

    def test_id_card_keeps_the_outer_edge_when_refinement_loses_support(self):
        photo = Image.new("RGB", (860, 850), (65, 45, 35))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((100, 200, 760, 620), fill=(195, 211, 220))
        rng = np.random.default_rng(5)
        for _ in range(12):
            x, y = int(rng.integers(115, 680)), int(rng.integers(202, 211))
            end_x = min(745, x + int(rng.integers(35, 160)))
            draw.line((x, y, end_x, y), fill=(70, 70, 70), width=int(rng.integers(1, 3)))
        quad = photo_normalize.detect_id_card_quad(photo)
        self.assertIsNotNone(quad)
        np.testing.assert_allclose(quad, [[100, 200], [760, 200], [760, 620], [100, 620]], atol=2)

    def test_id_card_local_ocr_uses_labels_and_reports_missing_evidence(self):
        ocr = Mock(side_effect=["无关", "签 发 机 关\n有 效 期 限", "", "", *(["姓名"] * 4)])
        preview = Image.new("RGB", (640, 404), "white")
        quad = photo_normalize._image_corners(preview.size)
        with patch.dict(sys.modules, {"pytesseract": SimpleNamespace(image_to_string=ocr)}):
            self.assertEqual(
                photo_normalize.detect_card_rotation(preview, quad, preview.size),
                (180, "id_card_labels"),
            )
            self.assertEqual(
                photo_normalize.detect_card_rotation(preview, quad, preview.size),
                (0, "id_card_orientation_unverified:labels"),
            )

    def test_id_card_recovers_the_long_axis_before_stretching_a_foreshortened_photo(self):
        card = Image.new("RGB", (640, 404), "#c3d3dc")
        ImageDraw.Draw(card).rectangle((40, 39, 105, 95), fill="#c51e21")
        corners = np.float32([[328, 218], [744, 246], [770, 818], [348, 854]])
        transform = cv2.getPerspectiveTransform(photo_normalize._image_corners(card.size), corners)
        photo = Image.fromarray(cv2.warpPerspective(
            np.array(card), transform, (1060, 1080), borderValue=(65, 45, 35),
        ))

        def recognizes_upright(preview, **_kwargs):
            red, _, blue = preview.getpixel((round(preview.width * 0.12), round(preview.height * 0.16)))
            return "姓名 民族 出生" if red > blue + 100 else ""

        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            photo.save(root / "oblique.png")
            ocr = SimpleNamespace(image_to_string=recognizes_upright)
            with patch.dict(sys.modules, {"pytesseract": ocr}):
                for rotation in ("auto", "90"):
                    with self.subTest(rotation=rotation):
                        output = root / f"{rotation}.pdf"
                        report = photo_normalize.normalize_photo_pdf(
                            root / "oblique.png", output,
                            document_type="id-card", page_size="original", rotation=rotation,
                        )
                        self.assertEqual(report["quad"]["source"], "id_card_edges")
                        self.assertEqual(report["rotation_clockwise"], 90)
                        self.assertEqual(report["rotation_reason"], "id_card_labels" if rotation == "auto" else "explicit")
                        np.testing.assert_allclose(report["quad"]["quad"], corners, atol=2)
                        with fitz.open(output) as document:
                            page = document[0]
                            self.assertAlmostEqual(page.rect.width * 25.4 / 72, 85.60, places=2)
                            raster = page.get_pixmap(dpi=150)
                            red, _, blue = raster.pixel(round(raster.width * 0.12), round(raster.height * 0.16))
                            self.assertGreater(red, blue + 100)

    def test_load_photo_bakes_exif_orientation(self):
        image = make_document_photo()
        exif = image.getexif()
        exif[274] = 6
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "oriented.jpg"
            image.save(path, exif=exif)

            loaded = photo_normalize.load_photo(path)

        self.assertEqual(loaded.size, (1200, 900))

    def test_detects_document_quad(self):
        quad = photo_normalize.detect_document_quad(make_document_photo())

        self.assertIsNotNone(quad)
        self.assertEqual(quad.shape, (4, 2))
        self.assertTrue(photo_normalize._quad_is_convex(photo_normalize._order_quad(quad)))

    def test_detects_paper_edges_over_dark_wood_grain(self):
        for seed in (3, 11):
            with self.subTest(seed=seed):
                photo = make_wood_desk_photo(seed)

                quad = photo_normalize.detect_document_quad(photo)

                self.assertIsNotNone(quad)
                points = photo_normalize._order_quad(quad)
                self.assertTrue(photo_normalize._quad_is_convex(points))
                # The wood grain is dark and locally high-contrast, but it is red-brown
                # rather than neutral black; it must not be mistaken for content that
                # sits outside the paper.
                self.assertLess(abs(points[0][0] - 170), 30)
                self.assertLess(abs(points[0][1] - 120), 30)

    def test_exterior_neutral_ink_still_rejects_candidate(self):
        photo = make_wood_desk_photo(5)
        draw = ImageDraw.Draw(photo)
        draw.rectangle((20, 420, 130, 440), fill="black")
        draw.rectangle((20, 470, 130, 490), fill="black")
        draw.rectangle((20, 520, 130, 540), fill="black")

        quad = photo_normalize.detect_document_quad(photo)

        self.assertIsNone(quad)

    def test_detects_complete_paper_when_desk_glare_joins_its_contour(self):
        photo = Image.new("RGB", (920, 1210), (110, 40, 21))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((120, 120, 759, 1025), fill="white")
        draw.ellipse((730, 140, 980, 345), fill=(220, 215, 207))

        quad, completed_edge = photo_normalize._detect_document_quad(photo)

        self.assertIsNotNone(quad)
        self.assertIsNone(completed_edge)
        np.testing.assert_allclose(
            quad, [[120, 120], [759, 120], [759, 1025], [120, 1025]], atol=7,
        )

    def test_extrapolates_top_and_left_edges_in_the_photo_pipeline(self):
        original = Image.new("RGB", (920, 1210), "steelblue")
        corners = ((125, 126), (758, 95), (769, 1000), (120, 1030))
        draw = ImageDraw.Draw(original)
        draw.polygon(corners, fill="white")
        draw.rectangle((385, 580, 475, 650), fill="black")
        with tempfile.TemporaryDirectory() as tempdir:
            directory = Path(tempdir)
            for edge, crop in (("top", (0, 160)), ("left", (175, 0))):
                source = directory / f"{edge}.png"
                original.crop((*crop, *original.size)).save(source)
                for policy in ("a4", "original"):
                    with self.subTest(edge=edge, policy=policy):
                        output = directory / f"{edge}-{policy}.pdf"
                        report = photo_normalize.normalize_photo_pdf(
                            source, output, dpi=90, page_size=policy, rotation="0",
                        )
                        quad_meta = report["quad"]
                        self.assertEqual(quad_meta["source"], "paper_edges_extrapolated")
                        self.assertEqual(quad_meta["completed_edges"], [edge])
                        points = np.array(quad_meta["quad"])
                        np.testing.assert_allclose(points, np.array(corners) - crop, atol=25)
                        with fitz.open(output) as pdf:
                            rect = pdf[0].rect
                            if policy == "a4":
                                self.assertEqual(report["content_size"], report["output_size"])
                                self.assertAlmostEqual(rect.width * 25.4 / 72, 210, places=3)
                                self.assertAlmostEqual(rect.height * 25.4 / 72, 297, places=3)
                            else:
                                width, height = quad_meta["detected_size"]
                                self.assertAlmostEqual(rect.width / rect.height, width / height, places=4)
                            rendered = pdf[0].get_pixmap(dpi=90)
                            pixels = np.frombuffer(rendered.samples, dtype=np.uint8).reshape(
                                rendered.height, rendered.width, 3,
                            )
                        missing_area = pixels[0] if edge == "top" else pixels[:, 0]
                        self.assertTrue(np.all(missing_area >= 245))
                        self.assertGreater(np.count_nonzero(np.all(pixels < 90, axis=2)), 200)

    def test_cropped_photo_with_two_corners_and_short_sides_falls_back(self):
        photo = Image.new("RGB", (920, 590), "steelblue")
        draw = ImageDraw.Draw(photo)
        draw.rectangle((120, 0, 759, 500), fill="white")
        for top in range(85, 410, 35):
            draw.rectangle((175, top, 700, top + 8), fill="black")
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "two-corners.png"
            photo.save(source)
            report = photo_normalize.normalize_photo_pdf(
                source, source.with_suffix(".pdf"), rotation="0", dpi=80,
            )
        self.assertIn(report["quad"]["source"], ("content_subject", "full_image"))
        self.assertNotIn("completed_edges", report["quad"])

    def test_frame_cut_with_inconsistent_visible_paper_is_rejected(self):
        photo = Image.new("RGB", (920, 1040), "steelblue")
        draw = ImageDraw.Draw(photo)
        draw.rectangle((120, 0, 759, 850), fill="white")
        draw.polygon(((120, 300), (225, 429), (120, 558)), fill="steelblue")

        self.assertIsNone(photo_normalize.detect_document_quad(photo))

    def test_exterior_corner_cleanup_keeps_disconnected_colored_ink(self):
        desk = (110, 40, 21)
        photo = Image.new("RGB", (640, 820), desk)
        draw = ImageDraw.Draw(photo)
        draw.polygon(((116, 100), (540, 100), (540, 720), (100, 720), (100, 120)), fill="white")
        draw.rectangle((110, 115, 116, 121), fill=desk)
        quad = np.float32([[100, 100], [540, 100], [540, 720], [100, 720]])
        matrix, size, _ = photo_normalize._paper_projection(photo.size, quad)
        raster = photo_normalize._warp_image(photo, matrix, size)

        photo_normalize._mask_colored_exterior_corners(photo, quad, matrix, raster)

        np.testing.assert_array_equal(raster[2, 2], (255, 255, 255))
        np.testing.assert_array_equal(raster[17, 13], desk)

    def test_detects_content_subject_without_full_paper_edges(self):
        subject = photo_normalize.detect_content_subject(make_partial_document_photo())

        self.assertIsNotNone(subject)
        self.assertEqual(subject["component_count"], 8)
        self.assertEqual(subject["total_component_count"], 8)
        self.assertGreater(subject["ink_coverage"], 0.99)
        left, top, right, bottom = subject["bbox"]
        self.assertGreaterEqual(left, 350)
        self.assertGreaterEqual(top, 100)
        self.assertLessEqual(right, 940)
        self.assertLessEqual(bottom, 560)

    def test_content_subject_rejects_unverified_secondary_text_cluster(self):
        # Two clusters without a reliable paper boundary may be one form.
        diagnostics = {}
        subject = photo_normalize.detect_content_subject(
            make_overlapping_document_photo(), diagnostics=diagnostics,
        )
        self.assertIsNone(subject)
        self.assertEqual(diagnostics["status"], "rejected_crop")
        self.assertEqual(diagnostics["reason"], "outside_text")
        self.assertGreater(diagnostics["outside_text_fraction"], 0.1)

    def test_content_subject_fallback_preserves_secondary_text_and_stamp(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            source = root / "overlap.png"
            make_overlapping_document_photo_with_secondary_stamp().save(source)
            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)):
                report = photo_normalize.normalize_photo_pdf(
                    source, root / "output.pdf", rotation="0", page_size="original",
                    dpi=120, report_file=root / "report.json",
                )

            self.assertEqual(report["quad"]["source"], "full_image")
            self.assertEqual(report["quad"]["content_subject"]["reason"], "outside_text")
            self.assertEqual(report["quad"]["detected_size"], (1200, 800))
            self.assertEqual(report["content_size"], report["output_size"])
            with fitz.open(root / "output.pdf") as doc:
                rendered = doc[0].get_pixmap(dpi=120)
                pixels = np.frombuffer(rendered.samples, dtype=np.uint8).reshape(
                    rendered.height, rendered.width, 3,
                )
            self.assertLess(pixels[125:135, 100:250].mean(), 45)
            self.assertLess(pixels[130:141, 650:900].mean(), 45)
            red = pixels[220:380, 95:255].astype(np.int16)
            self.assertGreater(((red[:, :, 0] - red[:, :, 1]) > 40).sum(), 100)

    def test_content_subject_rejects_blank_table_outside_crop(self):
        for table_left, table_right in ((65, 535), (65, 810), (0, 470), (65, 220)):
            with self.subTest(table_left=table_left, table_right=table_right):
                image = Image.new("RGB", (1200, 800), "white")
                draw = ImageDraw.Draw(image)
                for y in range(120, 550, 50):
                    draw.rectangle((690, y, 1100, y + 20), fill="black")
                for y in (440, 510, 580, 650, 720):
                    draw.line((table_left, y, table_right, y), fill="black", width=3)
                for x in (table_left, (table_left + table_right) // 2, table_right):
                    draw.line((x, 440, x, 720), fill="black", width=3)

                diagnostics = {}
                subject = photo_normalize.detect_content_subject(image, diagnostics=diagnostics)
                self.assertIsNone(subject)
                self.assertEqual(diagnostics["reason"], "outside_table")
                self.assertLess(diagnostics["outside_text_fraction"], 0.05)

    def test_content_subject_does_not_mistake_background_outline_for_table(self):
        image = make_partial_document_photo()
        draw = ImageDraw.Draw(image)
        draw.rectangle((3, 3, 1196, 796), outline="black", width=3)
        subject = photo_normalize.detect_content_subject(image)
        self.assertIsNotNone(subject)
        self.assertLess(subject["bbox"][2] - subject["bbox"][0], 650)

    def test_content_subject_keeps_text_at_the_frame_bottom(self):
        subject = photo_normalize.detect_content_subject(
            make_document_photo_with_bottom_text()
        )

        self.assertIsNotNone(subject)
        self.assertEqual(subject["component_count"], 14)
        self.assertGreaterEqual(subject["bbox"][3], 780)

    def test_content_subject_drops_wide_ground_band(self):
        subject = photo_normalize.detect_content_subject(
            make_document_photo_with_ground_band()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["bbox"][3], 760)
        self.assertLessEqual(subject["bbox"][3], 790)

    def test_content_subject_keeps_blank_table_below_text(self):
        subject = photo_normalize.detect_content_subject(
            make_partial_document_with_blank_table()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["structural_table_component_count"], 1)
        self.assertGreaterEqual(subject["bbox"][3], 735)

    def test_line_cluster_corrects_tilted_blank_table(self):
        page = make_partial_document_with_blank_table()
        corners = photo_normalize._image_corners(page.size)
        camera = photo_normalize.cv2.getPerspectiveTransform(
            corners,
            np.float32([[12, 8], [1190, 18], [1185, 792], [8, 784]]),
        )
        captured = Image.fromarray(photo_normalize._warp_image(page, camera, page.size))

        frame = photo_normalize._structural_table_frame(captured)
        matrix, size, report = photo_normalize._table_projection(captured)

        self.assertIsNotNone(frame)
        self.assertEqual(report["source"], "line_cluster")
        self.assertEqual(report["status"], "applied")
        self.assertFalse(np.array_equal(matrix, np.eye(3)))
        self.assertGreater(size[0], 0)
        self.assertGreater(size[1], 0)

    def test_merged_horizontal_coverage_does_not_count_repeated_hough_segments(self):
        segments = [
            (400, 100, 200, 500, 200, 0),
            (400, 101, 201, 499, 201, 0),
            (300, 495, 200, 795, 200, 0),
        ]

        coverage = photo_normalize._merged_horizontal_coverage(segments, 1200)

        self.assertEqual(coverage, 695)
        self.assertLess(coverage, sum(segment[0] for segment in segments))

    def test_three_isolated_horizontal_rules_do_not_trigger_line_cluster(self):
        page = Image.new("RGB", (1200, 800), "steelblue")
        draw = ImageDraw.Draw(page)
        for top in (150, 390, 630):
            draw.line((180, top, 1020, top), fill="black", width=4)

        self.assertIsNone(photo_normalize._structural_table_frame(page))

    def test_mismatched_horizontal_rule_endpoints_do_not_trigger_line_cluster(self):
        page = Image.new("RGB", (1200, 800), "steelblue")
        draw = ImageDraw.Draw(page)
        draw.line((80, 150, 900, 150), fill="black", width=4)
        draw.line((420, 390, 1140, 390), fill="black", width=4)
        draw.line((180, 630, 920, 630), fill="black", width=4)
        draw.line((60, 150, 60, 630), fill="black", width=4)
        draw.line((1150, 150, 1150, 630), fill="black", width=4)

        self.assertIsNone(photo_normalize._structural_table_frame(page))

    def test_dense_text_rules_do_not_trigger_line_cluster(self):
        page = Image.new("RGB", (1200, 800), "steelblue")
        draw = ImageDraw.Draw(page)
        for top in range(150, 691, 45):
            draw.rectangle((300, top, 900, top + 18), fill="black")
        draw.line((300, 150, 300, 690), fill="black", width=4)
        draw.line((900, 150, 900, 690), fill="black", width=4)

        self.assertIsNone(photo_normalize._structural_table_frame(page))

    def test_line_cluster_prefers_supported_table_over_earlier_page_rule(self):
        page = Image.new("RGB", (1200, 800), "steelblue")
        draw = ImageDraw.Draw(page)
        draw.line((80, 80, 1120, 80), fill="black", width=4)
        draw.rectangle((300, 450, 900, 750), outline="black", width=4)
        for top in (550, 650):
            draw.line((300, top, 900, top), fill="black", width=4)

        frame = photo_normalize._structural_table_frame(page)

        self.assertIsNotNone(frame)
        self.assertGreater(frame[:, 1].min(), 350)

    def test_text_projection_corrects_tilted_page_without_a_table(self):
        page = make_rotated_text_document_photo()

        matrix, size, table_report, text_report = photo_normalize._refine_page_geometry(page, 0)

        self.assertEqual(table_report["status"], "no_reliable_frame")
        self.assertEqual(text_report["status"], "applied")
        self.assertGreater(abs(text_report["angle_deg"]), 1.5)
        self.assertFalse(np.array_equal(matrix, np.eye(3)))
        self.assertGreater(size[0], page.width)
        self.assertGreater(size[1], page.height)

    def test_text_projection_keeps_a_better_line_cluster_correction(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "blank-table.png"
            target = Path(tempdir) / "blank-table.pdf"
            page = make_partial_document_with_blank_table()
            camera = photo_normalize.cv2.getPerspectiveTransform(
                photo_normalize._image_corners(page.size),
                np.float32([[12, 8], [1190, 18], [1185, 792], [8, 784]]),
            )
            captured = photo_normalize._warp_image(page, camera, page.size)
            Image.fromarray(captured).save(source)

            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)):
                metadata = photo_normalize.normalize_photo_pdf(
                    source,
                    target,
                    rotation="0",
                    page_size="original",
                    dpi=110,
                )

            self.assertEqual(metadata["table_alignment"]["status"], "applied")
            self.assertEqual(metadata["text_deskew"]["status"], "table_aligned")

    def test_text_projection_rejects_line_cluster_that_worsens_text(self):
        page = make_conflicting_text_and_table_photo()

        matrix, size, table_report, text_report = photo_normalize._refine_page_geometry(page, 0)

        self.assertIsNotNone(photo_normalize._structural_table_frame(page))
        self.assertEqual(table_report["source"], "line_cluster")
        self.assertEqual(table_report["status"], "rejected_text_residual")
        self.assertGreater(
            abs(table_report["text_angle_candidate_deg"]),
            abs(table_report["text_angle_before_deg"]),
        )
        self.assertEqual(text_report["status"], "applied")
        self.assertFalse(np.array_equal(matrix, np.eye(3)))
        self.assertGreater(size[0], page.width)
        self.assertGreater(size[1], page.height)

    def test_text_projection_rejects_opposite_band_angles(self):
        for bands in ([3, -3, 3], [-3, 3, -3], [-0.7, 0.4, 1.7]):
            with self.subTest(bands=bands):
                matrix, size, report = photo_normalize._text_rotation_projection(
                    (1200, 800), bands[1], bands
                )

                self.assertEqual(report["status"], "inconsistent_text_angles")
                np.testing.assert_array_equal(matrix, np.eye(3))
                self.assertEqual(size, (1200, 800))

        matrix, size, report = photo_normalize._text_rotation_projection(
            (1200, 800), 3, [2.8, 3, 3.2]
        )
        self.assertEqual(report["status"], "applied")
        self.assertFalse(np.array_equal(matrix, np.eye(3)))

        matrix, size, report = photo_normalize._text_rotation_projection(
            (1200, 800), 3.1, [3, 3.1, 4.4]
        )
        self.assertEqual(report["status"], "applied")
        self.assertFalse(np.array_equal(matrix, np.eye(3)))

    def test_text_projection_rejects_line_cluster_with_text_residual(self):
        page = make_conflicting_text_and_table_photo(text_angle=3, table_angle=2)

        matrix, size, table_report, text_report = photo_normalize._refine_page_geometry(page, 0)

        self.assertIsNotNone(photo_normalize._structural_table_frame(page))
        self.assertEqual(table_report["source"], "line_cluster")
        self.assertEqual(table_report["status"], "rejected_text_residual")
        self.assertGreater(abs(table_report["text_angle_candidate_deg"]), 0.3)
        self.assertEqual(text_report["status"], "applied")
        self.assertFalse(np.array_equal(matrix, np.eye(3)))

    def test_text_projection_keeps_offset_two_column_page_upright(self):
        for row_offset in (-15, 8, 15, 30):
            with self.subTest(row_offset=row_offset):
                page = make_two_column_text_photo(row_offset=row_offset)

                matrix, size, table_report, text_report = photo_normalize._refine_page_geometry(page, 0)

                self.assertEqual(table_report["status"], "no_reliable_frame")
                self.assertEqual(text_report["status"], "within_tolerance")
                np.testing.assert_array_equal(matrix, np.eye(3))
                self.assertEqual(size, page.size)

    def test_text_projection_still_corrects_a_tilted_two_column_page(self):
        for rotate in (-3.0, -1.25, 1.25, 3.0):
            with self.subTest(rotate=rotate):
                page = make_two_column_text_photo(row_offset=15, rotate=rotate)

                matrix, size, table_report, text_report = photo_normalize._refine_page_geometry(page, 0)

                self.assertEqual(text_report["status"], "applied")
                self.assertAlmostEqual(text_report["angle_deg"], -rotate, delta=0.3)
                self.assertFalse(np.array_equal(matrix, np.eye(3)))
                self.assertGreater(size[0], page.width)
                self.assertGreater(size[1], page.height)

    def test_text_rotation_skips_columns_with_conflicting_angles(self):
        matrix, size, report = photo_normalize._text_rotation_projection(
            (1200, 900), 1.6, [1.6, 1.6, 1.6], column_angles=(-2, 2),
        )

        self.assertEqual(report["status"], "inconsistent_text_angles")
        self.assertEqual(report["column_angles_deg"], [-2, 2])
        np.testing.assert_array_equal(matrix, np.eye(3))
        self.assertEqual(size, (1200, 900))

    def test_content_subject_keeps_dense_wide_text_at_the_frame_bottom(self):
        subject = photo_normalize.detect_content_subject(
            make_document_photo_with_wide_bottom_text()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["bbox"][3], 793)

    def test_content_subject_keeps_primary_stamp_near_overlapping_page(self):
        subject = photo_normalize.detect_content_subject(
            make_document_photo_with_stamp_near_overlapping_page()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["artifact_component_count"], 1)
        self.assertGreaterEqual(subject["bbox"][2], 970)

    def test_content_subject_requires_multiple_lines(self):
        image = Image.new("RGB", (640, 860), (145, 115, 85))
        draw = ImageDraw.Draw(image)
        draw.rectangle((174, 124, 336, 133), fill="black")

        self.assertIsNone(photo_normalize.detect_content_subject(image))

    def test_content_subject_keeps_adjacent_stamp_outside_text_bounds(self):
        subject = photo_normalize.detect_content_subject(
            make_partial_document_photo_with_stamp()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["artifact_component_count"], 1)
        _, _, right, bottom = subject["bbox"]
        self.assertGreaterEqual(right, 1040)
        self.assertGreaterEqual(bottom, 670)

    def test_content_subject_keeps_distant_colored_stamp(self):
        subject = photo_normalize.detect_content_subject(
            make_partial_document_photo_with_distant_stamp()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["artifact_component_count"], 1)
        self.assertLessEqual(subject["bbox"][0], 80)

    def test_content_subject_keeps_faded_stamp_that_creates_secondary_components(self):
        subject = photo_normalize.detect_content_subject(
            make_partial_document_photo_with_faded_stamp()
        )

        self.assertIsNotNone(subject)
        self.assertGreaterEqual(subject["artifact_component_count"], 1)
        self.assertLessEqual(subject["bbox"][0], 80)

    def test_photo_pipeline_uses_content_subject_after_paper_edge_failure(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "partial.png"
            target = Path(tempdir) / "partial.pdf"
            report_target = Path(tempdir) / "partial.json"
            make_partial_document_photo().save(source)

            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)):
                metadata = photo_normalize.normalize_photo_pdf(
                    source,
                    target,
                    rotation="0",
                    dpi=110,
                    report_file=report_target,
                )

            self.assertEqual(metadata["quad"]["source"], "content_subject")
            self.assertEqual(metadata["quad"]["content_subject"]["component_count"], 8)
            self.assertEqual(metadata["page_size"], "a4")
            content_width, content_height = metadata["content_size"]
            self.assertLessEqual(content_width, metadata["output_size"][0])
            self.assertLessEqual(content_height, metadata["output_size"][1])
            self.assertAlmostEqual(content_width / content_height, 555 / 382, delta=0.01)
            saved_metadata = json.loads(report_target.read_text(encoding="utf-8"))
            self.assertEqual(saved_metadata["quad"]["source"], "content_subject")
            with fitz.open(target) as document:
                self.assertEqual(len(document), 1)
                self.assertAlmostEqual(document[0].rect.width * 25.4 / 72, 297, places=3)
                self.assertAlmostEqual(document[0].rect.height * 25.4 / 72, 210, places=3)

    def test_photo_pipeline_preserves_stamp_found_by_content_subject(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "partial-with-stamp.png"
            target = Path(tempdir) / "partial-with-stamp.pdf"
            make_partial_document_photo_with_stamp().save(source)

            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)):
                metadata = photo_normalize.normalize_photo_pdf(
                    source, target, rotation="0", dpi=110
                )

            self.assertEqual(metadata["quad"]["source"], "content_subject")
            self.assertGreaterEqual(
                metadata["quad"]["content_subject"]["artifact_component_count"], 1
            )
            with fitz.open(target) as document:
                rendered = document[0].get_pixmap(dpi=110, colorspace=fitz.csRGB)
                pixels = np.frombuffer(rendered.samples, dtype=np.uint8).reshape(
                    rendered.height, rendered.width, 3
                )
            stamp_pixels = (
                pixels[:, :, 0].astype(np.int16) - pixels[:, :, 1].astype(np.int16)
            ) > 40
            self.assertGreater(int(stamp_pixels.sum()), 100)

    def test_photo_pipeline_preserves_distant_stamp_found_by_content_subject(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "distant-stamp.png"
            target = Path(tempdir) / "distant-stamp.pdf"
            make_partial_document_photo_with_distant_stamp().save(source)

            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)):
                metadata = photo_normalize.normalize_photo_pdf(
                    source, target, rotation="0", dpi=110
                )

            self.assertGreaterEqual(
                metadata["quad"]["content_subject"]["artifact_component_count"], 1
            )
            with fitz.open(target) as document:
                rendered = document[0].get_pixmap(dpi=110, colorspace=fitz.csRGB)
                pixels = np.frombuffer(rendered.samples, dtype=np.uint8).reshape(
                    rendered.height, rendered.width, 3
                )
            stamp_pixels = (
                pixels[:, :, 0].astype(np.int16) - pixels[:, :, 1].astype(np.int16)
            ) > 40
            self.assertGreater(int(stamp_pixels.sum()), 100)

    def test_perspective_normalize_outputs_rectangle(self):
        image = make_document_photo()
        quad = photo_normalize.detect_document_quad(image)

        transform, size, metadata = photo_normalize._paper_projection(image.size, quad)
        normalized = photo_normalize._warp_image(image, transform, size)

        self.assertTrue(metadata["quad_detected"])
        self.assertEqual(normalized.shape[:2], (size[1], size[0]))
        self.assertLess(size[0] / size[1], 1.0)
        self.assertGreater(size[0], 300)
        self.assertGreater(size[1], 400)

    def test_table_projection_corrects_an_inner_rule_and_keeps_the_paper(self):
        page = Image.new("RGB", (800, 1100), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((140, 190, 680, 900), outline="black", width=3)
        for row in (335, 490, 720):
            draw.line((140, row, 680, row), fill="black", width=3)
        draw.line((240, 190, 240, 900), fill="black", width=3)

        cv2 = photo_normalize.cv2
        corners = photo_normalize._image_corners(page.size)
        camera = cv2.getPerspectiveTransform(
            corners, np.float32([[20, 7], [792, 24], [763, 1080], [4, 1092]])
        )
        captured = Image.fromarray(photo_normalize._warp_image(page, camera, page.size))
        correction, output_size, report = photo_normalize._table_projection(captured)
        self.assertEqual(report["status"], "applied")

        inner_rule = np.float32([[[240, 200], [240, 890]]])
        before = cv2.perspectiveTransform(inner_rule, camera)[0]
        after = cv2.perspectiveTransform(inner_rule, correction @ camera)[0]
        self.assertGreater(abs(before[1, 0] - before[0, 0]), 5)
        self.assertLess(abs(after[1, 0] - after[0, 0]), 2)

        projected_paper = cv2.perspectiveTransform(corners[None], correction)[0]
        self.assertTrue(np.all(projected_paper >= -0.001))
        self.assertTrue(np.all(projected_paper <= np.array(output_size) - 1 + 0.001))

    def test_single_tilted_outline_does_not_trigger_table_projection(self):
        page = Image.new("RGB", (800, 1100), "white")
        draw = ImageDraw.Draw(page)
        draw.polygon(((160, 180), (670, 200), (685, 885), (150, 900)), outline="black", width=3)

        matrix, size, report = photo_normalize._table_projection(page)

        self.assertEqual(report["status"], "no_reliable_frame")
        self.assertEqual(size, page.size)
        np.testing.assert_array_equal(matrix, np.eye(3))

    def test_shadow_normalization_reduces_block_variation(self):
        image = make_document_photo(shadow=True)

        enhanced = photo_normalize.normalize_illumination(image)

        self.assertLess(
            photo_normalize._shadow_score(enhanced),
            photo_normalize._shadow_score(image),
        )

    def test_shadow_normalization_reduces_color_cast(self):
        tinted_array = np.full((400, 300, 3), (226, 234, 245), dtype=np.uint8)
        image = Image.fromarray(tinted_array)

        enhanced = photo_normalize.normalize_illumination(image)
        enhanced_array = np.asarray(enhanced)

        self.assertLess(
            float(enhanced_array[:, :, 2].mean() - enhanced_array[:, :, 0].mean()),
            float(tinted_array[:, :, 2].mean() - tinted_array[:, :, 0].mean()),
        )

    def test_contrast_enhances_ink_and_preserves_faint_line_and_stamp(self):
        page = Image.new("RGB", (400, 540), (210, 210, 210))
        draw = ImageDraw.Draw(page)
        draw.line((70, 180, 330, 180), fill=(100, 100, 100), width=3)
        draw.line((70, 260, 330, 260), fill=(175, 175, 175), width=2)
        draw.ellipse((135, 355, 265, 485), outline=(157, 67, 67), width=3)

        base = np.asarray(photo_normalize.normalize_illumination(page, contrast_strength=0))
        boosted = np.asarray(photo_normalize.normalize_illumination(page))

        self.assertGreater(
            boosted[170, 200].mean() - boosted[180, 200].mean(),
            base[170, 200].mean() - base[180, 200].mean() + 10,
        )
        self.assertGreater(boosted[252, 200].mean() - boosted[260, 200].mean(), 12)
        self.assertGreater(int(boosted[355, 200, 0]) - int(boosted[355, 200, 1]), 30)

    def test_auto_page_size_uses_a4_for_document_ratio(self):
        portrait_size, portrait_policy = photo_normalize.resolve_page_size(
            (2480, 3508), "auto", 300
        )
        landscape_size, landscape_policy = photo_normalize.resolve_page_size(
            (3508, 2480), "auto", 300
        )

        self.assertEqual(portrait_size, (2480, 3508))
        self.assertEqual(portrait_policy, "auto_a4")
        self.assertEqual(landscape_size, (3508, 2480))
        self.assertEqual(landscape_policy, "auto_a4")
        narrow_size, narrow_policy = photo_normalize.resolve_page_size(
            (2480, 3224), "auto", 300
        )
        self.assertEqual(narrow_size, (2480, 3508))
        self.assertEqual(narrow_policy, "auto_a4")

    def test_detected_paper_fills_a4_and_keeps_corner_ink(self):
        photo = Image.new("RGB", (860, 1040), "steelblue")
        draw = ImageDraw.Draw(photo)
        draw.rectangle((110, 100, 749, 939), fill="white")
        for left, top in ((130, 120), (704, 120), (130, 894), (704, 894)):
            draw.rectangle((left, top, left + 25, top + 25), fill="black")

        dpi = 90
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            photo.save(source)
            for rotation, options, dimensions_mm in (
                ("0", {}, (210, 297)),
                ("90", {"page_size": "auto"}, (297, 210)),
            ):
                with self.subTest(rotation=rotation):
                    target = Path(tempdir) / f"output-{rotation}.pdf"
                    report = photo_normalize.normalize_photo_pdf(
                        source, target, dpi=dpi, rotation=rotation, **options,
                    )
                    self.assertTrue(report["quad"]["quad_detected"])
                    self.assertEqual(report["content_size"], report["output_size"])
                    with fitz.open(target) as document:
                        self.assertAlmostEqual(document[0].rect.width * 25.4 / 72, dimensions_mm[0], places=3)
                        self.assertAlmostEqual(document[0].rect.height * 25.4 / 72, dimensions_mm[1], places=3)
                        raster = document[0].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
                        pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                            raster.height, raster.width,
                        )
                    corner_height = round(raster.height * 0.05)
                    corner_width = round(raster.width * 0.05)
                    for rows in (slice(corner_height), slice(-corner_height, None)):
                        for columns in (slice(corner_width), slice(-corner_width, None)):
                            self.assertGreater(np.count_nonzero(pixels[rows, columns] < 90), 30)

    def test_default_pdf_canvas_is_exact_a4_without_detected_paper(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "wide.png"
            target = Path(tempdir) / "output.pdf"
            Image.new("RGB", (720, 400), "white").save(source)

            metadata = photo_normalize.normalize_photo_pdf(source, target, dpi=110, rotation="0")
            self.assertEqual(metadata["page_size"], "a4")
            self.assertEqual(metadata["table_alignment"]["status"], "no_paper_quad")
            content_width, content_height = metadata["content_size"]
            self.assertAlmostEqual(content_width / content_height, 720 / 400, delta=0.004)
            self.assertLess(content_height, metadata["output_size"][1])
            with fitz.open(target) as document:
                self.assertEqual(len(document), 1)
                self.assertAlmostEqual(document[0].rect.width * 25.4 / 72, 297, places=3)
                self.assertAlmostEqual(document[0].rect.height * 25.4 / 72, 210, places=3)

    def test_ambiguous_paper_edge_preserves_heading_outside_white_panel(self):
        self._assert_heading_outside_panel_is_preserved((223, 191, 145))

    def test_ink_outside_panel_preserved_on_darker_paper(self):
        self._assert_heading_outside_panel_is_preserved((145, 115, 85))

    def _assert_heading_outside_panel_is_preserved(self, paper_color):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            report_file = Path(tempdir) / "report.json"
            photo = Image.new("RGB", (640, 860), paper_color)
            draw = ImageDraw.Draw(photo)
            draw.rectangle((142, 204, 504, 699), fill="white")
            draw.rectangle((174, 124, 336, 133), fill="black")
            photo.save(source)

            photo_normalize.normalize_photo_pdf(
                source, target, rotation="0", page_size="original", dpi=100, report_file=report_file
            )

            metadata = json.loads(report_file.read_text(encoding="utf-8"))
            self.assertFalse(metadata["quad"]["quad_detected"])
            self.assertEqual(metadata["output_size"], [640, 860])
            with fitz.open(target) as document:
                rendered = document[0].get_pixmap(dpi=100, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(rendered.samples, dtype=np.uint8).reshape(
                    rendered.height, rendered.width
                )
                self.assertLess(pixels[126:130, 200:300].mean(), 90)

    def test_pipeline_rejects_overwriting_source(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.jpg"
            make_document_photo().save(source)

            with self.assertRaisesRegex(ValueError, "不能覆盖"):
                photo_normalize.normalize_photo_pdf(source, source)

    def test_sidecar_paths_cannot_alias_source_or_each_other(self):
        with tempfile.TemporaryDirectory() as tempdir:
            folder = Path(tempdir)
            source = folder / "photo.png"
            target = folder / "output.pdf"
            debug_target = folder / "debug.png"
            make_document_photo().save(source)
            original = source.read_bytes()
            alias = folder / "alias.png"
            alias.symlink_to(source)
            cases = (
                {"report_file": source},
                {"debug_image": alias},
                {"report_file": target},
                {"debug_image": debug_target, "report_file": debug_target},
            )
            for options in cases:
                with self.subTest(options=options):
                    with self.assertRaisesRegex(ValueError, "不能覆盖"):
                        photo_normalize.normalize_photo_pdf(source, target, **options)
                    self.assertEqual(source.read_bytes(), original)
                    self.assertFalse(any(path.exists() for path in (debug_target, target)))

    def test_existing_outputs_remain_intact(self):
        with tempfile.TemporaryDirectory() as tempdir:
            folder = Path(tempdir)
            source = folder / "photo.png"
            target = folder / "output.pdf"
            debug_target = folder / "debug.png"
            report_target = folder / "report.json"
            make_document_photo().save(source)
            for existing in (target, debug_target, report_target):
                with self.subTest(path=existing):
                    existing.write_bytes(b"previous output")
                    with self.assertRaisesRegex(FileExistsError, "输出已存在"):
                        photo_normalize.normalize_photo_pdf(
                            source, target, debug_image=debug_target, report_file=report_target
                        )
                    self.assertEqual(existing.read_bytes(), b"previous output")
                    existing.unlink()

    def test_output_created_during_publish_is_preserved(self):
        with tempfile.TemporaryDirectory() as tempdir:
            folder = Path(tempdir)
            source = folder / "photo.png"
            target = folder / "output.pdf"
            report_target = folder / "report.json"
            Image.new("RGB", (120, 160), "white").save(source)
            publish = os.link

            def race(staged, destination):
                if destination == target:
                    target.write_bytes(b"other process output")
                publish(staged, destination)

            with patch.object(photo_normalize.os, "link", side_effect=race):
                with self.assertRaises(FileExistsError):
                    photo_normalize.normalize_photo_pdf(
                        source, target, rotation="0", dpi=35, report_file=report_target
                    )
            self.assertEqual(target.read_bytes(), b"other process output")
            self.assertFalse(report_target.exists())
            self.assertEqual(set(folder.iterdir()), {source, target})

    def test_multipage_tiff_requires_splitting(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "pages.tiff"
            target = Path(tempdir) / "output.pdf"
            first = Image.new("RGB", (160, 220), "white")
            second = Image.new("RGB", first.size, "black")
            first.save(source, save_all=True, append_images=[second])

            with self.assertRaisesRegex(ValueError, "只接受单帧"):
                photo_normalize.normalize_photo_pdf(source, target)
            self.assertFalse(target.exists())
            with Image.open(source) as image:
                self.assertEqual(image.n_frames, 2)

    def test_manual_quad_overrides_detection_and_reports_manual_source(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)

            with patch.object(photo_normalize, "_detect_document_quad", return_value=(None, None)), \
                    patch.object(photo_normalize, "detect_content_subject", return_value=None):
                report = photo_normalize.normalize_photo_pdf(
                    source,
                    target,
                    rotation="0",
                    page_size="original",
                    dpi=110,
                    quad=[[0.189, 0.100], [0.889, 0.150], [0.822, 0.900], [0.122, 0.842]],
                )

            self.assertEqual(report["quad"]["source"], "manual")
            self.assertTrue(report["quad"]["quad_detected"])
            self.assertEqual(report["quad"]["content_subject"], {"status": "not_detected"})
            with fitz.open(target) as document:
                raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(raster.samples, dtype=np.uint8)
            self.assertGreater(np.count_nonzero(pixels < 60), 200)

    def test_manual_quad_rejects_invalid_corners(self):
        for quad in (
            [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]],
            [[0.1, 0.1], [0.5, 0.1], [0.9, 0.1], [0.5, 0.1]],
            [[0.1, 0.1], [1.4, 0.1], [0.9, 0.9], [0.1, 0.9]],
        ):
            with self.subTest(quad=quad), tempfile.TemporaryDirectory() as tempdir:
                source = Path(tempdir) / "photo.png"
                target = Path(tempdir) / "output.pdf"
                make_document_photo().save(source)
                with self.assertRaises(ValueError):
                    photo_normalize.normalize_photo_pdf(
                        source, target, rotation="0", dpi=110, quad=quad,
                    )
                self.assertFalse(target.exists())

    def test_manual_quad_orders_diamond_and_any_corner_permutation(self):
        diamond = [[0.5, 0.05], [0.95, 0.5], [0.5, 0.95], [0.05, 0.5]]
        ordered = photo_normalize._order_quad_clockwise(np.asarray(diamond, dtype=np.float32))
        self.assertEqual(
            [tuple(point) for point in ordered.round(2)],
            [(0.5, 0.05), (0.95, 0.5), (0.5, 0.95), (0.05, 0.5)],
        )

        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            make_document_photo().save(source)
            reference = photo_normalize._manual_quad(
                [[0.19, 0.10], [0.89, 0.15], [0.82, 0.90], [0.12, 0.84]], (900, 1200),
            )
            for shift in range(4):
                rotated = [[0.19, 0.10], [0.89, 0.15], [0.82, 0.90], [0.12, 0.84]]
                rotated = rotated[shift:] + rotated[:shift]
                with self.subTest(shift=shift):
                    candidate = photo_normalize._manual_quad(rotated, (900, 1200))
                    np.testing.assert_allclose(candidate, reference, atol=1e-3)

    def test_manual_quad_full_frame_quad_reaches_every_page_edge(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "frame.png"
            target = Path(tempdir) / "output.pdf"
            image = Image.new("RGB", (300, 400), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 0, 299, 399), outline="black", width=3)
            image.save(source)

            report = photo_normalize.normalize_photo_pdf(
                source,
                target,
                rotation="0",
                page_size="original",
                dpi=110,
                quad=[[0, 0], [1, 0], [1, 1], [0, 1]],
            )

            self.assertEqual(report["quad"]["source"], "manual")
            with fitz.open(target) as document:
                raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                    raster.height, raster.width,
                )
            for rows, columns in (
                (slice(None), slice(0, 2)), (slice(None), slice(-2, None)),
                (slice(0, 2), slice(None)), (slice(-2, None), slice(None)),
            ):
                self.assertLess(int(pixels[rows, columns].min()), 90)

    def test_manual_quad_fills_a4_like_detected_paper(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)

            report = photo_normalize.normalize_photo_pdf(
                source,
                target,
                rotation="0",
                page_size="a4",
                dpi=110,
                quad=[[0.19, 0.10], [0.89, 0.15], [0.82, 0.90], [0.12, 0.84]],
            )

            self.assertEqual(report["page_size"], "a4")
            self.assertEqual(report["content_size"], report["output_size"])
            self.assertAlmostEqual(report["output_size"][0] / report["output_size"][1], 210 / 297, places=3)

    def test_manual_quad_restores_page_photographed_at_45_degrees(self):
        page = Image.new("RGB", (600, 800), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((0, 0, 599, 799), outline="black", width=6)
        for top in range(120, 700, 60):
            for left in range(80, 500, 70):
                draw.rectangle((left, top, left + 45, top + 14), fill="black")
        rotated = page.rotate(
            45, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white",
        )
        self.assertEqual(rotated.size, (990, 990))

        # 该四角序列曾在旧起点算法下被横置；起点轮换与顺逆时针输入都必须还原为竖版
        quad = [[0, 0.429], [0.428, 0], [1, 0.573], [0.571, 1]]
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "rotated.png"
            rotated.save(source)
            for shift in range(4):
                for direction in (1, -1):
                    candidate = np.roll(np.array(quad)[::direction], shift, axis=0).tolist()
                    with self.subTest(shift=shift, direction=direction):
                        target = Path(tempdir) / f"output-{shift}-{direction}.pdf"
                        report = photo_normalize.normalize_photo_pdf(
                            source,
                            target,
                            rotation="0",
                            page_size="a4",
                            dpi=110,
                            quad=candidate,
                        )

                        self.assertEqual(report["quad"]["source"], "manual")
                        self.assertGreater(report["output_size"][1], report["output_size"][0])
                        with fitz.open(target) as document:
                            raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                            pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                                raster.height, raster.width,
                            )
                        rows, columns = np.nonzero(pixels < 100)
                        self.assertGreater(
                            int(rows.max() - rows.min()), int(columns.max() - columns.min()),
                            "竖版页面被横置",
                        )

    def test_manual_quad_keeps_upright_page_whose_opposite_corner_is_flatter(self):
        # 真实竖拍页面的四角：上边比下边平、右边比左边直。2.18.0 曾因对角起点的
        # “倾斜度”更小而把整页转了 180°，这里要求页首色块仍在输出页的上方。
        quad = [(102, 100), (618, 104), (636, 886), (62, 878)]
        page_width, page_height = 1240, 1754
        canvas = Image.new("RGB", (700, 934), "white")
        page = Image.new("RGB", (page_width, page_height), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((124, 53, 1116, 140), fill="black")      # 页首标题块
        draw.rectangle((744, 1649, 1054, 1704), fill="black")   # 页尾签名块
        transform = photo_normalize.cv2.getPerspectiveTransform(
            np.float32([[0, 0], [page_width - 1, 0], [page_width - 1, page_height - 1], [0, page_height - 1]]),
            np.float32(quad),
        )
        captured = photo_normalize.cv2.warpPerspective(
            np.asarray(page), transform, canvas.size, borderValue=(255, 255, 255),
        )

        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "upright.png"
            target = Path(tempdir) / "output.pdf"
            Image.fromarray(captured).save(source)
            report = photo_normalize.normalize_photo_pdf(
                source,
                target,
                rotation="0",
                page_size="original",
                dpi=110,
                quad=[[x / 699, y / 933] for x, y in quad],
            )

            self.assertEqual(report["quad"]["source"], "manual")
            self.assertGreater(report["output_size"][1], report["output_size"][0])
            with fitz.open(target) as document:
                raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                    raster.height, raster.width,
                )
        band = pixels.shape[0] // 6
        top_ink = int(np.count_nonzero(pixels[:band] < 100))
        bottom_ink = int(np.count_nonzero(pixels[-band:] < 100))
        self.assertGreater(top_ink, bottom_ink * 4, "页面被上下颠倒")

    def test_manual_quad_start_corner_survives_perspective_and_input_order(self):
        # 任意“大致正拍”的竖版页面：小角度旋转加四角独立扰动下，
        # 8 种输入顺序都必须把同一个角选为左上角。
        rng = np.random.default_rng(20261127)
        checked = 0
        for _ in range(150):
            width, height = 1000.0, 1333.0
            page_width = rng.uniform(420, 520)
            page_height = page_width * rng.uniform(1.2, 1.5)
            left, top = (width - page_width) / 2, (height - page_height) / 2
            corners = np.float32([
                [left, top], [left + page_width, top],
                [left + page_width, top + page_height],
                [left, top + page_height],
            ])
            angle = float(np.deg2rad(rng.uniform(-35, 35)))
            rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
            corners = (corners - corners.mean(axis=0)) @ rotation.T + corners.mean(axis=0)
            corners += rng.uniform(-1, 1, (4, 2)) * page_width * 0.02
            corners = corners.astype(np.float32)
            if not photo_normalize.cv2.isContourConvex(corners):
                continue
            quad = (corners / np.array([width - 1, height - 1])).tolist()
            checked += 1
            for shift in range(4):
                for direction in (1, -1):
                    candidate = np.roll(np.array(quad)[::direction], shift, axis=0).tolist()
                    with self.subTest(sample=checked, shift=shift, direction=direction):
                        ordered = photo_normalize._manual_quad(candidate, (1000, 1333))
                        np.testing.assert_allclose(ordered[0], corners[0], atol=0.01)
        self.assertGreater(checked, 120)

    def test_parse_quad_accepts_chinese_commas_and_rejects_wrong_count(self):
        self.assertEqual(
            photo_normalize.parse_quad("0.1，0.2，0.3，0.4，0.5，0.6，0.7，0.8"),
            [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6], [0.7, 0.8]],
        )
        with self.assertRaisesRegex(ValueError, "8 个数字"):
            photo_normalize.parse_quad("0.1,0.2,0.3")

    def test_binarize_renders_binary_page_and_reports_thresholds(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)

            report = photo_normalize.normalize_photo_pdf(
                source, target, rotation="0", page_size="original", dpi=110, binarize=True,
            )

            binarization = report["binarization"]
            self.assertEqual(binarization["status"], "applied")
            self.assertEqual(binarization["mode"], "auto")
            self.assertTrue(150 < binarization["low"] < binarization["high"] <= 235)
            self.assertEqual(report["illumination"]["status"], "binarized")
            with fitz.open(target) as document:
                raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(raster.samples, dtype=np.uint8)
            midtones = np.count_nonzero((pixels > 70) & (pixels < 190))
            self.assertLess(midtones / pixels.size, 0.02)
            self.assertGreater(np.count_nonzero(pixels < 60), 200)

    def test_manual_binarize_thresholds_are_reported(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)

            report = photo_normalize.normalize_photo_pdf(
                source, target, rotation="0", page_size="original", dpi=110,
                binarize=True, binarize_high=212, binarize_low=185,
            )

            self.assertEqual(
                report["binarization"],
                {"status": "applied", "mode": "manual", "high": 212.0, "low": 185.0},
            )

    def test_auto_binarize_clears_shadow_and_keeps_text(self):
        photo = Image.new("RGB", (760, 1040), "steelblue")
        draw = ImageDraw.Draw(photo)
        draw.rectangle((80, 80, 680, 960), fill="white")
        for top in range(180, 861, 44):
            draw.rectangle((110, top, 650, top + 12), fill="black")
        shadow_array = np.asarray(photo).astype(np.int16)
        shadow_array[:, :380] = (shadow_array[:, :380] * 0.72).astype(np.int16)
        photo = Image.fromarray(np.clip(shadow_array, 0, 255).astype(np.uint8))
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "shadow.png"
            target = Path(tempdir) / "output.pdf"
            photo.save(source)

            report = photo_normalize.normalize_photo_pdf(
                source, target, rotation="0", page_size="original", dpi=110, binarize=True,
            )

            self.assertEqual(report["quad"]["source"], "paper_edges")
            self.assertEqual(report["binarization"]["mode"], "auto")
            with fitz.open(target) as document:
                raster = document[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
                pixels = np.frombuffer(raster.samples, dtype=np.uint8).reshape(
                    raster.height, raster.width,
                )
        height, width = pixels.shape
        shadow_blank = pixels[
            round(height * 0.015):round(height * 0.09),
            round(width * 0.03):round(width * 0.25),
        ]
        self.assertGreater(float((shadow_blank >= 250).mean()), 0.98)
        self.assertGreater(np.count_nonzero(pixels < 60), 200)

    def test_binarize_rejects_inverted_thresholds(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)
            with self.assertRaisesRegex(ValueError, "黑白化阈值"):
                photo_normalize.normalize_photo_pdf(
                    source,
                    target,
                    rotation="0",
                    dpi=110,
                    binarize=True,
                    binarize_high=180,
                    binarize_low=200,
                )
            self.assertFalse(target.exists())

    def test_binarize_rejects_partial_manual_thresholds(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)
            with self.assertRaisesRegex(ValueError, "须同时提供"):
                photo_normalize.normalize_photo_pdf(
                    source, target, rotation="0", dpi=110,
                    binarize=True, binarize_high=212,
                )
            self.assertFalse(target.exists())

    def test_default_report_keeps_2_17_2_shape(self):
        with tempfile.TemporaryDirectory() as tempdir:
            source = Path(tempdir) / "photo.png"
            target = Path(tempdir) / "output.pdf"
            make_document_photo().save(source)

            report = photo_normalize.normalize_photo_pdf(
                source, target, rotation="0", page_size="original", dpi=110,
            )

            self.assertNotIn("binarization", report)
            self.assertNotIn("status", report["illumination"])
            self.assertEqual(
                set(report["illumination"]),
                {"strength", "contrast_strength", "before_shadow_score", "after_shadow_score"},
            )

    def test_binarize_handles_flat_and_thin_stroke_extremes(self):
        white = Image.new("RGB", (240, 320), "white")
        black = Image.new("RGB", (240, 320), "black")
        ramp = Image.new("RGB", (240, 320), "white")
        ImageDraw.Draw(ramp).rectangle((60, 60, 180, 64), fill=(120, 120, 120))

        for label, image, expected_min, expected_max, stroke in (
            ("white", white, 255, 255, False),
            ("black", black, 0, 0, False),
            ("stroke", ramp, 0, 255, True),
        ):
            with self.subTest(label=label):
                output = photo_normalize.binarize_page(image)
                pixels = np.asarray(output.convert("L"))
                self.assertEqual(int(pixels.min()), expected_min)
                self.assertEqual(int(pixels.max()), expected_max)
                if stroke:
                    self.assertLess(int(pixels[60:65, 80:160].min()), 40)


if __name__ == "__main__":
    unittest.main()
