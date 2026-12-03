"""Build complete exports for new jobs and upgrade reports saved by older releases."""
import json
from pathlib import Path
from uuid import uuid4

from .reports import make_pdf
from .snapshots import make_snapshots, snapshot_names

# The ZIP schema is unchanged. Version the visual template independently so
# existing app processes can still serve a newly rendered PDF from this schema.
EXPORT_VERSION = 3
REPORT_TEMPLATE_VERSION = 6
RESULT_FILES = ("segmentation.nii.gz", "report.pdf", "result.json")


def ensure_exports(case, job, paths: dict[str, Path], directory: Path):
    image_dir = directory / "images"
    result_path = directory / "result.json"
    expected_images = snapshot_names()
    try:
        saved = json.loads(result_path.read_text("utf-8"))
        current = (saved.get("export", {}).get("format_version") == EXPORT_VERSION
                   and saved.get("export", {}).get("report", {}).get("template_version") == REPORT_TEMPLATE_VERSION
                   and saved.get("case_id") == case.id and saved.get("job_id") == job.id
                   and (directory / "report.pdf").is_file()
                   and all((image_dir / name).is_file() for name in expected_images))
    except (OSError, ValueError, TypeError, AttributeError):
        current = False
    if current:
        return
    # Invalidate an older, incomplete ZIP before rebuilding its report.
    (directory / "results.zip").unlink(missing_ok=True)
    (directory / "images.zip").unlink(missing_ok=True)
    snapshots = make_snapshots(paths, directory / "segmentation.nii.gz", image_dir)
    pdf = make_pdf(case, job, image_dir, snapshots)
    exported = {"case_id": case.id, "case_name": case.name, "job_id": job.id,
                "case_geometry": case.geometry, **job.result,
                "export": {"format_version": EXPORT_VERSION, "snapshots": snapshots,
                           "report": {"pages": 1, "images": 12, "format": "A4", "language": "vi",
                                      "template_version": REPORT_TEMPLATE_VERSION},
                           "source_volumes": ["mri/" + path.name for path in paths.values()]}}
    for name, content in (("report.pdf", pdf), ("result.json", json.dumps(exported, ensure_ascii=False, indent=2).encode("utf-8"))):
        temporary = directory / (uuid4().hex[:12] + ".tmp")
        try:
            temporary.write_bytes(content)
            temporary.replace(directory / name)
        finally:
            temporary.unlink(missing_ok=True)
