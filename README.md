# BrainTumor AI

[![Validate Workspace](https://github.com/quoctu003/brain-tumor-segmentation/actions/workflows/ci.yml/badge.svg)](https://github.com/quoctu003/brain-tumor-segmentation/actions/workflows/ci.yml)
![Python 3.12 | 3.13](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![PyTorch & MONAI](https://img.shields.io/badge/3D%20U--Net-PyTorch%20%C2%B7%20MONAI-EE4C2C?logo=pytorch&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React 19 & NiiVue](https://img.shields.io/badge/Frontend-React%2019%20%C2%B7%20NiiVue%20WebGL2-61DAFB?logo=react&logoColor=0b1014)
![Dataset](https://img.shields.io/badge/Dataset-BraTS%202023%20GLI-66dcc3?labelColor=14191f)

Không gian nghiên cứu phân đoạn u não 3D đa chuỗi xung MRI (**T1n, T1c, T2w, T2-FLAIR**) sử dụng kiến trúc **3D Residual U-Net** (PyTorch / MONAI), tích hợp giao diện trực quan hóa 3 mặt phẳng & dựng khối 3D **NiiVue WebGL2**, định lượng thể tích lâm sàng (**WT, TC, ET**) và xuất báo cáo nghiên cứu chuẩn **1 trang A4 tiếng Việt**.

> [!IMPORTANT]
> Ứng dụng phục vụ mục đích nghiên cứu và minh họa kỹ thuật xử lý ảnh y sinh cục bộ (Local Research Workspace), không tích hợp xác thực đa người dùng và **không thay thế chẩn đoán lâm sàng**.

---

## Điểm nổi bật

- **Phân đoạn 3D đa phương thức chuẩn BraTS 2023:** Chuẩn hóa Z-score vùng mô não (`intensity > 0`) sau khi cắt ngưỡng phân vị `[0.5%, 99.5%]`, suy luận cửa sổ trượt `96 × 96 × 96` (`overlap = 0.5`, trọng số Gaussian) và lọc nhiễu thành phần liên thông `< 50 voxel`.
- **Trình xem MRI y khoa NiiVue (WebGL2):** Khám phá mượt mà 4 chuỗi xung trên 3 mặt phẳng trực giao (Axial, Coronal, Sagittal) và mô hình khối 3D theo quy ước **Radiological** (`R/L` đồng nhất giữa trình xem và báo cáo xuất ra), tùy chỉnh độ mờ lớp phủ thời gian thực.
- **Định lượng thể tích & Báo cáo A4 Lossless:** Tính thể tích thực ($\text{cm}^3$) trực tiếp từ định thức ma trận không gian `affine` của NIfTI; kết xuất báo cáo `report.pdf` đúng **1 trang A4** chữ vector tiếng Việt kèm **12 ảnh cắt lát PNG không nén suy hao** tại vị trí có diện tích u lớn nhất.
- **Kiểm định toàn vẹn & Vận hành một chạm:** Xác thực chữ ký **SHA-256** và hợp đồng tiền xử lý của checkpoint khi khởi động; tự động tạo môi trường `.venv`, build giao diện và chạy độc lập trên Windows/macOS/Linux (hỗ trợ cả SQLite cục bộ lẫn Docker + PostgreSQL 17).

---

## Kiến trúc hệ thống

```mermaid
flowchart LR
    subgraph Client["Giao diện Web (React 19 · TypeScript)"]
        UI["Quản lý ca & Lịch sử Job"]
        NV["NiiVue WebGL2<br/>3 Mặt phẳng & 3D"]
    end

    subgraph Server["Backend API & Worker (FastAPI)"]
        VAL["Kiểm định NIfTI<br/>Shape · Affine · Size Limit"]
        INF["3D Residual U-Net<br/>MONAI Sliding Window"]
        EXP["Kết xuất Báo cáo<br/>1-Page A4 PDF · 28 PNG · ZIP"]
    end

    subgraph Data["Lưu trữ Cục bộ"]
        DB[("SQLite WAL /<br/>PostgreSQL 17")]
        FS[("Storage<br/>MRI · Mask · Exports")]
    end

    UI <-->|"REST /api"| VAL
    NV <-- "NIfTI Stream" --> FS
    VAL --> DB
    VAL --> INF
    INF --> EXP
    EXP --> FS
    INF --> DB
```

---

## Kết quả thực nghiệm mô hình (3D Residual U-Net · V2)

Mô hình được huấn luyện trong [`notebooks/training.ipynb`](notebooks/training.ipynb) trên bộ dữ liệu **BraTS 2023 Adult Glioma** (`1.251` ca MRI từ `1.133` bệnh nhân), chia tập **theo bệnh nhân (Patient-level split)** chống rò rỉ dữ liệu: **874 ca Train** (`793` BN) · **183 ca Validation** (`170` BN) · **194 ca Test** (`170` BN).

- **Kiến trúc:** `channels = [16, 32, 64, 128, 256]`, `strides = [2, 2, 2, 2]`, `num_res_units = 2`, `InstanceNorm`, `Dropout = 0.2` (**4,81M tham số**).
- **Huấn luyện:** `DiceCELoss`, `AdamW` (`lr = 2e-4`, `weight_decay = 1e-4`), `CosineAnnealingLR`, `50 epochs` (cơ chế lưu checkpoint phục hồi mỗi 25 batch); chọn **Best Checkpoint tại Epoch 45**.

| Vùng đánh giá | Thành phần nhãn | Dice (%) | IoU (%) | Precision (%) | Recall (%) | HD95 (mm) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **WT** — Whole Tumor *(Toàn bộ vùng u)* | `1 + 2 + 3` | **92.05** | 85.95 | 92.55 | 92.43 | 7.99 |
| **TC** — Tumor Core *(Lõi u)* | `1 + 3` | **90.89** | 85.48 | 92.28 | 91.34 | 6.03 |
| **ET** — Enhancing Tumor *(U bắt thuốc)* | `3` | **85.18** *(86.90\*)* | 77.80 | 86.38 | 86.31 | 12.47 |
| **Trung bình (Mean — 194 ca Test)** | **WT · TC · ET** | **89.37** | **83.08** | **90.41** | **90.03** | **8.83** |

*\*Trên 189/194 ca Test thực sự có vùng bắt thuốc (`ET-positive`). Các chỉ số trên được ghi nhận từ tập Test độc lập của lần huấn luyện V2; khi suy luận ca mới không kèm nhãn chuẩn (ground truth), ứng dụng chỉ báo cáo thể tích định lượng.*

---

## Cài đặt và khởi chạy nhanh

Yêu cầu **Python 3.12–3.13**, **Node.js 22.12+ hoặc 24** và kết nối Internet cho lần cài đặt đầu tiên. Ứng dụng chạy tốt trên cả CPU hoặc GPU CUDA, không bắt buộc cài Docker.

```bash
git clone https://github.com/quoctu003/brain-tumor-segmentation.git
cd brain-tumor-segmentation
```

Hoặc chọn **Code → Download ZIP** và giải nén vào ổ đĩa cục bộ:

- **Windows:** Mở trực tiếp `START_BRAINTUMOR.cmd` (hoặc `START_POSTGRES_DEMO.cmd` nếu muốn chạy qua Docker + PostgreSQL).
- **macOS / Linux:** Chạy `python3 scripts/launch.py`.

Launcher tự động khởi tạo `.venv`, cài đặt thư viện, đóng gói giao diện production và mở **`http://127.0.0.1:8080`**. Giữ cửa sổ terminal mở khi sử dụng; nhấn **Ctrl+C** để dừng an toàn.

---

## Nạp Checkpoint & Dữ liệu mẫu

**[Tải bộ dữ liệu & Inference Checkpoint V2 trên Google Drive](https://drive.google.com/drive/folders/1DiVBV9V008vfxkIfmepf5g5WlCrqBVpV?usp=drive_link)**

Giải nén thư mục inference bundle (chứa trực tiếp `model_metadata.json` cùng `unet_v2_best.pth` hoặc `unet_v1_demo.pth`; `evaluation.json` là tùy chọn), sau đó chạy lệnh nhập và xác thực SHA-256:

```bash
python scripts/prepare_model.py --bundle "DUONG_DAN_DEN_BUNDLE"
```

*(Trên macOS/Linux dùng `python3` nếu hệ thống không có bí danh `python`.)* Sau khi import thành công, khởi động lại ứng dụng để nạp model. Nếu chưa nạp checkpoint, giao diện quản lý và trình xem MRI 3D vẫn hoạt động bình thường.

---

## Quy trình sử dụng & Quy cách xuất kết quả

1. Bấm **Thêm ca MRI**, đặt tên nghiên cứu và chọn đủ 4 tệp NIfTI (`.nii` hoặc `.nii.gz`) ứng với `T1 Native (t1n)`, `T1 Contrast (t1c)`, `T2 Weighted (t2w)` và `T2 FLAIR (t2f)` của cùng một ca đã đồng đăng ký không gian theo chuẩn BraTS.
2. Bấm **Phân đoạn với AI** để chạy suy luận bất đồng bộ; theo dõi tiến trình, chuyển đổi chuỗi xung, bật/tắt lớp phủ vùng u (`1: NCR/NET`, `2: Phù nề`, `3: U bắt thuốc`) và xem biểu đồ thể tích.
3. Xuất dữ liệu nghiên cứu cho đúng lần chạy đang chọn trong lịch sử:
   - **Tải toàn bộ kết quả (`ZIP`):** Đóng gói nguyên vẹn byte của 4 chuỗi MRI gốc (`mri/`), mặt nạ phân đoạn 3D (`segmentation.nii.gz`), báo cáo `report.pdf`, bộ 28 ảnh PNG (`images/`), siêu dữ liệu `result.json` và hướng dẫn `README.txt`.
   - **Báo cáo PDF · 1 trang (`report.pdf`):** Trình bày gọn đúng 1 trang A4 tiếng Việt gồm thông tin hình học voxel, bảng thể tích `WT / TC / ET` (ba vùng lồng nhau, không cộng gộp) và lưới **12 ảnh phủ phân đoạn** (4 chuỗi × 3 mặt phẳng).
   - **Ảnh MRI và phân đoạn (`PNG / ZIP`):** Gồm 24 ảnh lát cắt đơn (4 chuỗi × 3 mặt phẳng × ảnh gốc/ảnh phủ AI) và 4 bảng tổng quan theo từng chuỗi xung.

> [!NOTE]
> - Ảnh báo cáo tự động chọn lát cắt có diện tích vùng u dự đoán lớn nhất trên từng mặt phẳng (hoặc lát giữa nếu mặt nạ rỗng), đồng bộ vị trí giữa cả 4 chuỗi xung, hiển thị theo hướng **Radiological** và bảo toàn tỷ lệ kích thước vật lý của voxel.
> - Đầu vào cần cùng kích thước ma trận và `affine` theo chuẩn BraTS (đơn vị `mm`); ứng dụng không tự động đăng ký ảnh (co-registration), tách sọ (skull-stripping) hay nội suy lại lưới voxel (resampling). Các kết quả lưu từ phiên bản cũ được tự động nâng cấp mẫu PDF/PNG mới ngay khi tải mà không cần chạy lại AI.

---

## Cấu trúc thư mục

```text
brain-tumor-segmentation/
├── backend/
│   ├── app/                  # FastAPI, kiểm định NIfTI, suy luận MONAI, xuất PDF/PNG/ZIP
│   ├── tests/                # 52 bài kiểm thử đơn vị & tích hợp (API, hình học, báo cáo, khóa luồng)
│   └── Dockerfile            # Container API cho chế độ Docker Compose + PostgreSQL
├── frontend/
│   ├── src/                  # Giao diện React 19, TypeScript, NiiVue 3D Viewer, biểu đồ thể tích
│   ├── e2e/                  # Kiểm thử đầu-cuối trên trình duyệt thật với Playwright (WebGL2)
│   └── Dockerfile            # Build giao diện tĩnh & cấu hình Nginx reverse proxy
├── notebooks/
│   └── training.ipynb        # Pipeline huấn luyện V2 có phục hồi checkpoint & đánh giá BraTS2023
├── scripts/                  # Trình khởi chạy tự động, nhập model, kiểm định ca thật & đóng gói
├── compose.yaml              # Triển khai PostgreSQL 17 + FastAPI + Nginx
└── START_BRAINTUMOR.cmd      # Điểm chạy một chạm trên Windows
```

---

## Kiểm thử & Xác minh chất lượng

Kích hoạt môi trường `.venv`, cài đặt `backend/requirements-dev.txt` và chạy trọn bộ kiểm thử:

```bash
# 1. Kiểm thử Backend (52 tests)
python -m pytest backend/tests -q

# 2. Kiểm thử Frontend, định dạng & đóng gói production
cd frontend
npm test
npm run format:check
npm run build

# 3. Kiểm thử trình duyệt đầu-cuối (Playwright WebGL2 với dữ liệu giả lập độc lập)
npm run test:e2e
```

Trên Windows có thể dùng `powershell -ExecutionPolicy Bypass -File scripts/test.ps1` để chạy `pytest` trong thư mục tạm ngắn gọn. Ngoài ra, dự án cung cấp hai công cụ kiểm định độc lập không ảnh hưởng dữ liệu người dùng:

```bash
# Kiểm định toàn trình một ca MRI thật bằng checkpoint thật
python scripts/verify_case.py --case-dir data/mri_cases/TEN_CA --report-dir storage/verification/TEN_CA

# Kiểm định xuất PDF/PNG/ZIP cho toàn bộ các ca đã lưu (chỉ đọc, không chạy lại AI)
python scripts/verify_saved_cases.py --source-storage DUONG_DAN_STORAGE --report-dir storage/verification/saved-cases
```

Bộ dữ liệu bệnh nhân, trọng số mô hình và dữ liệu ca cục bộ được tách biệt hoàn toàn khỏi Git theo quy định bảo mật và bản quyền dữ liệu nghiên cứu.
