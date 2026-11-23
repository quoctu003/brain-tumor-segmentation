"""Disposable backend for browser tests; never uses the user's case database.

The explicit --synthetic-model option exercises exports in CI without a trained
checkpoint. It is only available in this isolated test server, never the app.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


class SyntheticBrowserModel:
    def load(self):
        pass

    def status(self):
        return {"ready": True, "name": "Synthetic browser test fixture", "device": "cpu", "error": None,
                "training_epochs": 0, "selected_epoch": 0, "weights_sha256": "0" * 64, "test": None}

    def predict(self, paths, destination, progress):
        import nibabel as nib
        import numpy as np
        from app.imaging import region_volumes

        reference = nib.load(paths["t1n"], mmap=False)
        if reference.shape != (32, 32, 32):
            raise ValueError("The synthetic browser fixture only accepts 32 x 32 x 32 test volumes")
        mask = np.zeros(reference.shape, dtype=np.uint8)
        mask[8:24, 8:24, 8:24] = 2
        mask[11:21, 11:21, 11:21] = 1
        mask[14:18, 14:18, 14:18] = 3
        image = nib.Nifti1Image(mask, reference.affine)
        image.header.set_xyzt_units("mm")
        destination.parent.mkdir(parents=True, exist_ok=True)
        nib.save(image, destination)
        progress(90, "Synthetic browser fixture; no trained-model inference")
        return {"volumes_cm3": region_volumes(mask, reference.affine), "seconds": 0,
                "selected_epoch": 0, "training_epochs": 0, "model_state_id": "synthetic-browser-test-only",
                "weights_sha256": "0" * 64}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-model", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="braintumor-e2e-") as folder:
        storage = Path(folder)
        os.environ["STORAGE_DIR"] = str(storage)
        os.environ["DATABASE_URL"] = "sqlite:///" + (storage / "cases.db").as_posix()
        os.environ["DEVICE"] = "cpu"
        os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
        import torch
        import uvicorn
        torch.set_num_threads(4)
        from app.main import create_app
        app = create_app(model_service=SyntheticBrowserModel()) if args.synthetic_model else create_app()
        uvicorn.run(app, host="127.0.0.1", port=8086, log_level="warning")


if __name__ == "__main__":
    main()
