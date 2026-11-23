"""Verify complete exports of saved cases in disposable storage, without rerunning AI.

Requires backend development dependencies. The running API and its storage are read only.
"""
import argparse
from dataclasses import replace
from datetime import datetime
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


class ExportOnlyModel:
    def load(self):
        pass

    def status(self):
        return {"ready": False, "device": "cpu", "error": "Export verification only"}

    def predict(self, *args):
        raise AssertionError("Exporting saved predictions must not rerun inference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8080")
    parser.add_argument("--source-storage", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    args = parser.parse_args()
    from fastapi.testclient import TestClient
    from PIL import Image
    from pypdf import PdfReader
    from app.config import settings
    from app.database import Base, Case, Job, create_database
    from app.imaging import MODALITIES
    from app.main import create_app
    from app.snapshots import snapshot_names

    cases = []
    offset = 0
    while True:
        with urlopen(f"{args.api_url.rstrip('/')}/api/cases?limit=100&offset={offset}", timeout=30) as response:
            batch = json.load(response)
        cases.extend(batch)
        if len(batch) < 100:
            break
        offset += len(batch)
    source_root = (args.source_storage / "cases").resolve(strict=True)
    test_root = Path(os.getenv("LOCALAPPDATA", str(Path.home() / ".local/share"))) / "BrainTumorAI-tests"
    test_root.mkdir(parents=True, exist_ok=True)
    args.report_dir.mkdir(parents=True, exist_ok=True)
    summaries = []
    with tempfile.TemporaryDirectory(prefix="saved-exports-", dir=test_root) as temporary:
        storage = Path(temporary)
        config = replace(settings, storage=storage, database_url="sqlite:///" + (storage / "exports.db").as_posix())
        engine, sessions = create_database(config)
        Base.metadata.create_all(engine)
        try:
            with sessions.begin() as db:
                for case in cases:
                    job = case.get("latest_job")
                    if not job or job["status"] != "completed":
                        raise ValueError(f"Case {case['name']} does not have a completed latest result")
                    source = (source_root / case["id"]).resolve(strict=True)
                    if source.parent != source_root:
                        raise ValueError("Case path must stay within source storage")
                    destination = storage / "cases" / case["id"]
                    output = destination / "results" / job["id"]
                    output.mkdir(parents=True)
                    for modality in MODALITIES:
                        volume = next(source.glob(modality + ".nii*"))
                        shutil.copyfile(volume, destination / volume.name)
                    shutil.copyfile(source / "results" / job["id"] / "segmentation.nii.gz", output / "segmentation.nii.gz")
                    db.add(Case(id=case["id"], name=case["name"], geometry=case["geometry"]))
                    db.flush()
                    db.add(Job(id=job["id"], case_id=case["id"], status="completed", progress=100,
                               stage="Saved prediction", result=job["result"],
                               created_at=datetime.fromisoformat(job["created_at"]),
                               finished_at=datetime.fromisoformat(job["finished_at"]) if job.get("finished_at") else None))
        finally:
            engine.dispose()
        with TestClient(create_app(config, ExportOnlyModel())) as client:
            for case in cases:
                job = case["latest_job"]
                response = client.get(f"/api/jobs/{job['id']}/bundle")
                assert response.status_code == 200, response.text
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    expected = {"segmentation.nii.gz", "report.pdf", "result.json", "README.txt",
                                *("mri/" + next((storage / "cases" / case["id"]).glob(modality + ".nii*")).name for modality in MODALITIES),
                                *("images/" + name for name in snapshot_names())}
                    assert set(archive.namelist()) == expected
                    assert archive.testzip() is None
                    for modality in MODALITIES:
                        original = next((source_root / case["id"]).glob(modality + ".nii*"))
                        assert archive.read("mri/" + original.name) == original.read_bytes()
                    for name in snapshot_names():
                        with Image.open(io.BytesIO(archive.read("images/" + name))) as image:
                            image.verify()
                    pdf_bytes = archive.read("report.pdf")
                    pdf = PdfReader(io.BytesIO(pdf_bytes))
                    assert len(pdf.pages) == 1
                    assert pdf.pages[0].get_contents().get_data().count(b" Do") == 12
                    assert all(job["id"] in page.extract_text() for page in pdf.pages)
                    result = json.loads(archive.read("result.json"))
                    assert result["case_name"] == case["name"]
                    assert result["job_id"] == job["id"] and result["case_id"] == case["id"]
                    assert result["volumes_cm3"] == job["result"]["volumes_cm3"]
                    overview = archive.read("images/t2f_overview.png")
                directory = args.report_dir / case["id"]
                directory.mkdir(parents=True, exist_ok=True)
                (directory / "report.pdf").write_bytes(pdf_bytes)
                (directory / "results.zip").write_bytes(response.content)
                (directory / "t2f_overview.png").write_bytes(overview)
                summary = {"case": case["name"], "case_id": case["id"], "job_id": job["id"], "passed": True,
                           "inference_rerun": False, "source_mri_unchanged": True, "report_pages": len(pdf.pages),
                           "png_images": 28, "archive_entries": len(expected), "volumes_cm3": result["volumes_cm3"]}
                (directory / "verification.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
                summaries.append(summary)
                print(json.dumps(summary, ensure_ascii=True), flush=True)
    (args.report_dir / "verification.json").write_text(json.dumps(summaries, ensure_ascii=False, indent=2), "utf-8")


if __name__ == "__main__":
    main()
