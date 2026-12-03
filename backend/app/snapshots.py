"""Deterministic MRI snapshots from the case and the selected prediction, without WebGL."""
from pathlib import Path

import nibabel as nib
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .imaging import MODALITIES

PLANES = ("axial", "coronal", "sagittal")
LABEL_COLORS = {1: (239, 91, 108), 2: (77, 199, 150), 3: (250, 188, 83)}
PANEL = 384


def snapshot_names():
    return [f"{modality}_{plane}_{kind}.png" for modality in MODALITIES
            for plane in PLANES for kind in ("original", "overlay")] + [f"{modality}_overview.png" for modality in MODALITIES]


def _font(size=15):
    # Pillow's bundled font works on Windows, Linux and macOS.
    return ImageFont.load_default(size=size)


def _slice(array, axis, index):
    plane = np.flipud(np.take(array, index, axis=axis).T)
    return np.fliplr(plane) if axis else plane


def _panel(pixels, spacing, title, directions):
    image = Image.fromarray(pixels)
    width, height = image.size
    physical = (width * spacing[0], height * spacing[1])
    scale = (PANEL - 56) / max(physical)
    size = tuple(max(1, round(value * scale)) for value in physical)
    image = image.resize(size, Image.Resampling.BILINEAR)
    panel = Image.new("RGB", (PANEL, PANEL + 32), (10, 14, 18))
    panel.paste(image, ((PANEL - size[0]) // 2, 32 + (PANEL - size[1]) // 2))
    draw = ImageDraw.Draw(panel)
    draw.text((PANEL // 2, 14), title, font=_font(14), fill="white", anchor="mm")
    left, right, top, bottom = directions
    for xy, text in [((14, 32 + PANEL // 2), left), ((PANEL - 14, 32 + PANEL // 2), right),
                     ((PANEL // 2, 45), top), ((PANEL // 2, PANEL + 18), bottom)]:
        draw.text(xy, text, fill=(128, 219, 203), font=_font(), anchor="mm")
    return panel


def make_snapshots(paths: dict[str, Path], mask_path: Path, destination: Path) -> dict:
    destination.mkdir(parents=True, exist_ok=True)
    report_dir = destination / "report"
    report_dir.mkdir(exist_ok=True)
    report_planes = {}
    mask_source = nib.load(mask_path, mmap=False)
    mask_nii = nib.as_closest_canonical(mask_source)
    mask = np.asarray(mask_nii.dataobj)
    if not np.isin(mask, [0, 1, 2, 3]).all():
        raise ValueError("Unsupported segmentation labels for snapshots")
    tumor = mask > 0
    # Each plane shows the slice with the largest predicted tumor area, including
    # an off-center lesion. All modalities use exactly the same three slices.
    indices = [int(np.argmax(tumor.sum(axis=tuple(i for i in range(3) if i != axis))))
               if tumor.any() else mask.shape[axis] // 2 for axis in range(3)]
    spacing = nib.affines.voxel_sizes(mask_nii.affine)
    specs = [("axial", 2, (0, 1), ("R", "L", "A", "P")),
             ("coronal", 1, (0, 2), ("R", "L", "S", "I")),
             ("sagittal", 0, (1, 2), ("P", "A", "S", "I"))]
    for modality in MODALITIES:
        source = nib.load(paths[modality], mmap=False)
        if source.shape != mask_source.shape or not np.allclose(source.affine, mask_source.affine, rtol=0, atol=1e-4):
            raise ValueError(f"{modality}: snapshot MRI and mask geometry differ")
        volume = nib.as_closest_canonical(source)
        array = np.asarray(volume.dataobj, dtype=np.float32)
        foreground = array[array > 0]
        low, high = np.percentile(foreground if foreground.size else array, [0.5, 99.5])
        sheet = Image.new("RGB", (3 * PANEL, 2 * (PANEL + 32)), (10, 14, 18))
        for column, (plane, axis, in_plane, directions) in enumerate(specs):
            values = _slice(array, axis, indices[axis])
            gray = (np.clip((values - low) / max(float(high - low), 1e-6), 0, 1) * 255).astype(np.uint8)
            rgb = np.repeat(gray[..., None], 3, axis=-1)
            labels = _slice(mask, axis, indices[axis])
            blended = rgb.copy()
            for label, color in LABEL_COLORS.items():
                region = labels == label
                blended[region] = np.rint(0.5 * rgb[region] + 0.5 * np.array(color)).astype(np.uint8)
            # Preserve native slice pixels and physical aspect ratio for the PDF;
            # crop only empty background, keeping a margin around all signal.
            foreground_y, foreground_x = np.nonzero((values > 0) | (labels > 0))
            if foreground_y.size:
                x0, x1 = max(0, int(foreground_x.min()) - 3), min(values.shape[1], int(foreground_x.max()) + 4)
                y0, y1 = max(0, int(foreground_y.min()) - 3), min(values.shape[0], int(foreground_y.max()) + 4)
            else:
                x0, y0, x1, y1 = 0, 0, values.shape[1], values.shape[0]
            Image.fromarray(blended[y0:y1, x0:x1]).save(report_dir / f"{modality}_{plane}.png")
            report_planes[f"{modality}_{plane}"] = {
                "pixels": [x1 - x0, y1 - y0], "crop_xyxy": [x0, y0, x1, y1],
                "size_mm": [float((x1 - x0) * spacing[in_plane[0]]), float((y1 - y0) * spacing[in_plane[1]])]}
            for row, (kind, pixels) in enumerate((("original", rgb), ("overlay", blended))):
                title = f"{modality.upper()} | {plane.title()} {indices[axis]} | {kind}"
                panel = _panel(pixels, spacing[list(in_plane)], title, directions)
                panel.save(destination / f"{modality}_{plane}_{kind}.png")
                sheet.paste(panel, (column * PANEL, row * (PANEL + 32)))
        sheet.save(destination / f"{modality}_overview.png")
    return {"orientation": "RAS canonical voxel axes; radiological display",
            "slice_indices_zero_based": {plane: indices[axis] for plane, axis, _, _ in specs},
            "selection": "Largest predicted tumor area per plane; middle slice if the mask is empty",
            "overlay_opacity": 0.5, "has_predicted_tumor": bool(tumor.any()),
            "oblique": bool(np.any(nib.affines.obliquity(mask_nii.affine) > 1e-3)),
            "report_planes": report_planes,
            "files": ["images/" + name for name in snapshot_names()]}
