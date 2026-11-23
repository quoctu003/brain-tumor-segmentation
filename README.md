# BrainTumor AI

Ứng dụng phân đoạn u não MRI bằng **3D U-Net**, với giao diện React, FastAPI, PyTorch/MONAI và trình xem MRI 3D NiiVue.

## Cài và chạy

Cần **Python 3.12–3.13**, **Node.js 22.12+ hoặc 24** và Internet cho lần cài đầu. CPU chạy được, không bắt buộc có GPU hay Docker.

```bash
git clone https://github.com/quoctu003/brain-tumor-segmentation.git
cd brain-tumor-segmentation
```

Hoặc tải **Code → Download ZIP** rồi giải nén vào ổ local.

- **Windows:** mở `START_BRAINTUMOR.cmd`.
- **macOS/Linux:** chạy `python3 scripts/launch.py`.

Launcher tự tạo `.venv`, cài thư viện, build giao diện và mở **http://127.0.0.1:8080**. Giữ terminal mở; nhấn **Ctrl+C** để dừng.

## Dataset và checkpoint

**[Tải dataset/checkpoint đã train trên Google Drive](https://drive.google.com/drive/folders/1DiVBV9V008vfxkIfmepf5g5WlCrqBVpV?usp=drive_link)**

Tải và giải nén inference bundle gồm `model_metadata.json` cùng `unet_v1_demo.pth` hoặc `unet_v2_best.pth`; `evaluation.json` là tùy chọn. Thư mục truyền vào phải chứa trực tiếp các file này:

```bash
python scripts/prepare_model.py --bundle "DUONG_DAN_DEN_BUNDLE"
```

Trên macOS/Linux dùng `python3` nếu máy không có lệnh `python`. Sau khi import, dừng và mở lại ứng dụng. Nếu chưa có checkpoint, giao diện vẫn chạy nhưng chức năng AI chưa sẵn sàng. Checkpoint raw/resume cần được export từ notebook trước khi import; quyền tải Drive phụ thuộc chủ thư mục.

## Sử dụng

Bấm **Thêm ca MRI**, chọn đủ `t1n`, `t1c`, `t2w`, `t2f` của cùng ca (`.nii`/`.nii.gz`), rồi bấm **Phân đoạn với AI**. Có thể xem ba mặt phẳng/3D và tải mask, PDF, JSON hoặc ZIP kết quả.

**Tải toàn bộ kết quả (ZIP)** bao gồm 4 chuỗi MRI gốc trong `mri/`, mask 3D `segmentation.nii.gz`, báo cáo `report.pdf` gọn đúng **1 trang A4 bằng tiếng Việt**, `result.json` và hướng dẫn. PDF có thông tin ca, thể tích WT/TC/ET và 12 ảnh phủ phân đoạn (4 chuỗi × 3 mặt phẳng), chữ vector và ảnh PNG giữ nguyên pixel lát cắt, không nén JPEG. Thư mục `images/` chứa 24 PNG (4 chuỗi × 3 mặt phẳng × ảnh gốc/ảnh phủ phân đoạn) cùng 4 ảnh tổng hợp; có thể tải riêng qua **Ảnh MRI và phân đoạn**. MRI gốc được giữ nguyên byte, kể cả định dạng `.nii`/`.nii.gz`.

Ảnh báo cáo dùng lát có diện tích vùng u dự đoán lớn nhất trên từng mặt phẳng; nếu mask rỗng thì dùng lát giữa. Cả 4 chuỗi dùng chung vị trí lát cắt. Ảnh PNG hiển thị theo hướng radiological, giữ tỷ lệ kích thước voxel; đây là ảnh minh họa cố định, không phải ảnh chụp vị trí đang xem trên viewer. Với ảnh chụp xiên, các mặt phẳng voxel chỉ xấp xỉ mặt phẳng giải phẫu, không resample. Kết quả cũ được bổ sung ảnh và tạo lại PDF/ZIP khi tải, không cần chạy lại AI. Khi chọn một lần chạy trong lịch sử, file xuất thuộc đúng lần chạy đó.

Đầu vào phải cùng shape/affine và đã tiền xử lý theo BraTS. Ứng dụng không tự registration, skull stripping hoặc resample.

Notebook train: [`notebooks/training.ipynb`](notebooks/training.ipynb). Model inference dùng best epoch 45 của lần train 50 epoch; test Dice mean ghi nhận trong metadata là **0.893744**, chưa phải kết quả đánh giá lại trong ứng dụng.

## Kiểm thử

Dùng Python trong `.venv`; cài thêm `backend/requirements-dev.txt`, rồi chạy:

```bash
python -m pytest backend/tests -q
cd frontend
npm test
npm run build
```

Kiểm tra một ca bằng model thật và lưu PDF/ZIP có ảnh:

```bash
python scripts/verify_case.py --case-dir data/mri_cases/TEN_CA --report-dir storage/verification/TEN_CA
```

Kiểm tra xuất file cho các ca đã lưu khi ứng dụng đang chạy (truyền thư mục storage ứng dụng đang dùng):

```bash
python scripts/verify_saved_cases.py --source-storage DUONG_DAN_STORAGE --report-dir storage/verification/saved-cases
```

Hai lệnh trên dùng dữ liệu kiểm tra riêng; lệnh thứ hai đọc kết quả đã lưu, không chạy lại AI và không sửa dữ liệu của ứng dụng đang mở.

Trên Windows có thể chạy `powershell -ExecutionPolicy Bypass -File scripts/test.ps1` để dùng thư mục kiểm thử riêng và tránh đường dẫn tạm quá dài.

Kiểm thử trình duyệt: build frontend rồi chạy `npm run test:e2e` trong `frontend/` (Python trong `.venv` cần nằm trên `PATH`). Playwright dùng MRI và mô hình giả lập được ghi rõ là dữ liệu kiểm thử, trong storage tạm riêng, để kiểm tra đủ upload → phân đoạn → báo cáo/ảnh/ZIP → lịch sử trên cả máy không có checkpoint. Kiểm tra checkpoint thật bằng `scripts/verify_case.py` riêng như trên.

Giao diện không hiển thị tài liệu API dành cho lập trình viên. Các liên kết cũ `/docs` và `/redoc` đưa về trang chính. Sau khi cập nhật mã nguồn, dừng bằng Ctrl+C rồi mở lại launcher để nạp backend mới.

Chỉ phục vụ nghiên cứu local, chưa có đăng nhập/phân quyền và không thay thế chẩn đoán y khoa. Dataset, checkpoint và dữ liệu ca được giữ ngoài Git.
