import io
import json
import zipfile

import nibabel as nib
import numpy as np
import pytest
from PIL import Image
from pypdf import PdfReader

from app.snapshots import make_snapshots, snapshot_names
from test_api import client, upload, wait_job


def completed_case(client, name="Ca MRI <đối chiếu> & kiểm tra"):
    case = upload(client, name=name).json()
    job = client.post(f"/api/cases/{case['id']}/inference").json()
    assert wait_job(client, job["id"])["status"] == "completed"
    return case, job


def test_complete_export_contains_sources_images_and_single_page_report(client, config):
    case, job = completed_case(client)
    response = client.get(f"/api/jobs/{job['id']}/bundle")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == 36
        for modality in ("t1n", "t1c", "t2w", "t2f"):
            assert archive.read(f"mri/{modality}.nii") == client.get(f"/api/cases/{case['id']}/volumes/{modality}").content
        for name in snapshot_names():
            with Image.open(io.BytesIO(archive.read("images/" + name))) as image:
                image.verify()
        pdf = PdfReader(io.BytesIO(archive.read("report.pdf")))
        assert len(pdf.pages) == 1
        assert case["name"] in pdf.pages[0].extract_text()
        assert "Mask không có voxel u" in pdf.pages[0].extract_text()
        assert pdf.pages[0].get_contents().get_data().count(b" Do") == 12
        assert all(job["id"] in page.extract_text() for page in pdf.pages)
        assert all(label in pdf.pages[0].extract_text() for label in ("T1 Native", "T1 Contrast", "T2 Weighted", "T2 FLAIR"))
        assert all(image.image.format == "PNG" for image in pdf.pages[0].images)
        assert all("/DCTDecode" not in str(obj.get_object().get("/Filter"))
                   for obj in pdf.pages[0]["/Resources"]["/XObject"].values())
        tiles = config.storage / "cases" / case["id"] / "results" / job["id"] / "images" / "report"
        originals = set()
        for path in tiles.glob("*.png"):
            with Image.open(path) as image:
                originals.add((image.size, image.convert("RGB").tobytes()))
        assert {(image.image.size, image.image.convert("RGB").tobytes())
                for image in pdf.pages[0].images} == originals
        exported = json.loads(archive.read("result.json"))
        assert exported["case_id"] == case["id"] and exported["job_id"] == job["id"]
        assert exported["export"]["snapshots"]["has_predicted_tumor"] is False
        assert exported["export"]["snapshots"]["slice_indices_zero_based"] == {"axial": 6, "coronal": 6, "sagittal": 6}
    images = client.get(f"/api/jobs/{job['id']}/artifacts/images")
    assert images.status_code == 200
    with zipfile.ZipFile(io.BytesIO(images.content)) as archive:
        assert set(archive.namelist()) == set(snapshot_names())
    image_package = config.storage / "cases" / case["id"] / "results" / job["id"] / "images.zip"
    modified = image_package.stat().st_mtime_ns
    assert client.get(f"/api/jobs/{job['id']}/artifacts/images").content == images.content
    assert image_package.stat().st_mtime_ns == modified


def test_old_saved_results_and_cached_zip_are_upgraded_without_inference(client, config):
    case, job = completed_case(client)
    directory = config.storage / "cases" / case["id"] / "results" / job["id"]
    original_mask = (directory / "segmentation.nii.gz").read_bytes()
    result = json.loads((directory / "result.json").read_text("utf-8"))
    result["export"]["report"].pop("template_version")
    (directory / "result.json").write_text(json.dumps(result), "utf-8")
    (directory / "report.pdf").write_bytes(b"old report without images")
    (directory / "results.zip").write_bytes(b"old incomplete ZIP")
    (directory / "images.zip").write_bytes(b"stale image ZIP")
    response = client.get(f"/api/jobs/{job['id']}/artifacts/report")
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 1
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/jobs/{job['id']}/artifacts/images").content)) as archive:
        assert set(archive.namelist()) == set(snapshot_names())
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/jobs/{job['id']}/bundle").content)) as archive:
        assert "mri/t1n.nii" in archive.namelist()
        assert "images/t2f_overview.png" in archive.namelist()
        assert archive.read("segmentation.nii.gz") == original_mask
    assert len(client.get(f"/api/cases/{case['id']}/jobs").json()) == 1


def test_missing_source_never_returns_an_incomplete_cached_bundle(client, config):
    case, job = completed_case(client)
    assert client.get(f"/api/jobs/{job['id']}/bundle").status_code == 200
    (config.storage / "cases" / case["id"] / "t1c.nii").unlink()
    assert client.get(f"/api/jobs/{job['id']}/bundle").status_code == 404
    assert client.get(f"/api/jobs/{job['id']}/artifacts/mask").status_code == 200


def test_exports_stay_with_the_selected_case_and_prediction(client):
    first, first_job = completed_case(client, "Ca thứ nhất")
    second, second_job = completed_case(client, "Ca thứ hai")
    rerun = client.post(f"/api/cases/{first['id']}/inference").json()
    assert wait_job(client, rerun["id"])["status"] == "completed"
    for case, job in ((first, first_job), (second, second_job), (first, rerun)):
        with zipfile.ZipFile(io.BytesIO(client.get(f"/api/jobs/{job['id']}/bundle").content)) as archive:
            result = json.loads(archive.read("result.json"))
            assert (result["case_id"], result["job_id"], result["case_name"]) == (case["id"], job["id"], case["name"])
            assert job["id"] in PdfReader(io.BytesIO(archive.read("report.pdf"))).pages[0].extract_text()


@pytest.mark.parametrize("affine", [np.eye(4), np.diag([-1, -2, 3, 1]),
                                    np.array([[0, 0, -3, 0], [2, 0, 0, 0], [0, -1, 0, 0], [0, 0, 0, 1]])])
def test_snapshot_slices_follow_affine_and_off_center_tumor(tmp_path, affine):
    shape = (12, 14, 16)
    mask = np.zeros(shape, np.uint8)
    mask[1:4, 7:11, 9:14] = 2
    mask[2, 8, 10] = 3
    mask_path = tmp_path / "mask.nii.gz"
    nib.save(nib.Nifti1Image(mask, affine), mask_path)
    paths = {}
    for index, modality in enumerate(("t1n", "t1c", "t2w", "t2f")):
        paths[modality] = tmp_path / f"{modality}.nii.gz"
        data = np.arange(np.prod(shape), dtype=np.float32).reshape(shape) + index * 100 + 1
        nib.save(nib.Nifti1Image(data, affine), paths[modality])
    info = make_snapshots(paths, mask_path, tmp_path / "images")
    canonical = np.asarray(nib.as_closest_canonical(nib.load(mask_path)).dataobj)
    for plane, axis in (("axial", 2), ("coronal", 1), ("sagittal", 0)):
        expected = int((canonical > 0).sum(axis=tuple(i for i in range(3) if i != axis)).argmax())
        assert info["slice_indices_zero_based"][plane] == expected
        pixels = np.asarray(Image.open(tmp_path / "images" / f"t2f_{plane}_overlay.png"))
        # Edema stays green on the matching MRI rather than becoming grayscale.
        assert np.any((pixels[..., 1].astype(int) - pixels[..., 0]) > 35)
    assert len(list((tmp_path / "images").glob("*.png"))) == 28


@pytest.mark.parametrize("affine,lesion_slices", [
    (np.eye(4), (slice(15, 18), slice(15, 18), slice(15, 18))),
    (np.diag([-1.0, -1.0, 1.0, 1.0]), (slice(2, 5), slice(2, 5), slice(15, 18))),
])
def test_radiological_orientation_places_right_anterior_superior_lesion_correctly(tmp_path, affine, lesion_slices):
    shape = (20, 20, 20)
    mask = np.zeros(shape, np.uint8)
    # Place tumor in Patient Right (+X), Anterior (+Y), Superior (+Z) world coordinates.
    mask[lesion_slices] = 2
    mask_path = tmp_path / "mask.nii.gz"
    nib.save(nib.Nifti1Image(mask, affine), mask_path)
    paths = {}
    base = np.full(shape, 50.0, dtype=np.float32)
    base[0, 0, 0] = 10.0
    base[-1, -1, -1] = 100.0
    for modality in ("t1n", "t1c", "t2w", "t2f"):
        paths[modality] = tmp_path / f"{modality}.nii.gz"
        nib.save(nib.Nifti1Image(base, affine), paths[modality])
    make_snapshots(paths, mask_path, tmp_path / "images")
    for plane, expect_left in (("axial", True), ("coronal", True), ("sagittal", False)):
        tile = np.asarray(Image.open(tmp_path / "images" / "report" / f"t2f_{plane}.png"))
        ys, xs = np.nonzero((tile[..., 1].astype(int) - tile[..., 0].astype(int)) > 35)
        assert ys.size > 0
        # Superior (Coronal/Sagittal) and Anterior (Axial) must appear in the upper half.
        assert ys.mean() < tile.shape[0] / 2
        # Patient Right (+X) must appear on the left half (R) in Axial/Coronal; Anterior (+Y) on the right half (A) in Sagittal.
        if expect_left:
            assert xs.mean() < tile.shape[1] / 2
        else:
            assert xs.mean() > tile.shape[1] / 2
