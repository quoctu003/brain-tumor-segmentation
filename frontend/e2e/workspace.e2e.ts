import { expect, test } from "@playwright/test";
import { gzipSync } from "node:zlib";
import { readFile } from "node:fs/promises";

// Synthetic NIfTI-1: no patient data, Drive download or trained model needed.
function syntheticMRI(channel: number) {
  const side = 32;
  const buffer = Buffer.alloc(352 + side ** 3 * 4);
  buffer.writeInt32LE(348, 0);
  buffer.writeInt16LE(3, 40);
  for (let axis = 0; axis < 3; axis++) {
    buffer.writeInt16LE(side, 42 + axis * 2);
    buffer.writeFloatLE(1, 80 + axis * 4);
    buffer.writeFloatLE(1, 280 + axis * 20);
  }
  buffer.writeInt16LE(16, 70); // float32
  buffer.writeInt16LE(32, 72);
  buffer.writeFloatLE(352, 108);
  buffer.writeFloatLE(1, 112);
  buffer[123] = 2; // mm
  buffer.writeInt16LE(1, 254); // sform: identity affine
  buffer.write("n+1\0", 344, "ascii");
  for (let voxel = 0; voxel < side ** 3; voxel++) {
    buffer.writeFloatLE(
      1 + ((voxel * 17 + channel * 13) % 199),
      352 + voxel * 4,
    );
  }
  return buffer;
}

test("manual upload accepts four MRI files and opens the study viewer", async ({
  page,
}, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 400)
      errors.push(`${response.status()} ${response.url()}`);
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/?demo=1");
  await expect(
    page.getByRole("button", { name: "Thêm ca MRI", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Mở demo", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Hướng dẫn demo", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Thêm ca MRI", exact: true }).click();
  await page.getByLabel("Tên ca nghiên cứu").fill("MRI 01");
  const inputs = [
    ["T1 Native", "t1n"],
    ["T1 Contrast", "t1c"],
    ["T2 Weighted", "t2w"],
    ["T2 FLAIR", "t2f"],
  ];
  for (const [index, [label, name]] of inputs.entries()) {
    const volume = syntheticMRI(index);
    await page.getByLabel(label, { exact: true }).setInputFiles({
      name: name === "t1n" ? "t1n.nii" : `${name}.nii.gz`,
      mimeType: "application/octet-stream",
      buffer: name === "t1n" ? volume : gzipSync(volume),
    });
  }
  const create = page.getByRole("button", {
    name: "Tạo ca nghiên cứu",
    exact: true,
  });
  await expect(create).toBeEnabled();
  await expect(create).toBeInViewport();
  await page.screenshot({
    path: testInfo.outputPath("manual-upload.png"),
    fullPage: true,
  });
  const uploaded = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/cases") &&
      response.request().method() === "POST",
  );
  await create.click();
  const uploadedResponse = await uploaded;
  expect(uploadedResponse.status()).toBe(201);
  const study = await uploadedResponse.json();
  await expect(
    page.getByRole("heading", { name: "MRI 01", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".viewer-canvas canvas")).toBeVisible();
  await expect(page.locator(".viewer-message")).toHaveCount(0, {
    timeout: 60_000,
  });
  const model = await (await page.request.get("/api/model")).json();
  const inference = page.getByRole("button", {
    name: "Phân đoạn với AI",
    exact: true,
  });
  expect(model.ready).toBe(true);
  await expect(inference).toBeEnabled();
  await expect(
    page.getByRole("link", { name: /Tải toàn bộ kết quả/ }),
  ).toHaveCount(0);
  for (const [label] of inputs) {
    await page.getByRole("button", { name: label, exact: true }).click();
    await expect(page.locator(".viewer-canvas canvas")).toBeVisible();
    await expect(page.locator(".viewer-message")).toHaveCount(0, {
      timeout: 60_000,
    });
  }
  await page.getByRole("button", { name: "3D", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "3D", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "3 mặt phẳng", exact: true }).click();
  await page.screenshot({
    path: testInfo.outputPath("manual-viewer.png"),
    fullPage: true,
  });
  await test.step("segment the synthetic fixture and download complete results", async () => {
    await inference.click();
    const bundleLink = page.getByRole("link", { name: /Tải toàn bộ kết quả/ });
    await expect(bundleLink).toBeVisible({ timeout: 90_000 });
    await expect(page.locator(".viewer-message")).toHaveCount(0, {
      timeout: 60_000,
    });
    const jobId = (await bundleLink.getAttribute("href"))!.split("/")[3];
    const exported = await (
      await page.request.get(`/api/jobs/${jobId}/artifacts/json`)
    ).json();
    expect(exported.case_id).toBe(study.id);
    expect(exported.job_id).toBe(jobId);
    expect(exported.export.snapshots.files).toHaveLength(28);
    expect(exported.export.report.pages).toBe(1);
    expect(exported.export.report.images).toBe(12);
    expect(exported.model_state_id).toBe("synthetic-browser-test-only");
    for (const [link, extension] of [
      [bundleLink, "_results.zip"],
      [page.getByRole("link", { name: /Báo cáo PDF/ }), "_report.pdf"],
      [page.getByRole("link", { name: /Ảnh MRI và phân đoạn/ }), "_images.zip"],
    ] as const) {
      const pending = page.waitForEvent("download");
      await link.click();
      const download = await pending;
      expect(await download.failure()).toBeNull();
      expect(download.suggestedFilename()).toBe(study.id + extension);
      const bytes = await readFile((await download.path())!);
      if (extension.endsWith(".pdf"))
        expect(bytes.subarray(0, 4).toString()).toBe("%PDF");
      else {
        expect(bytes.subarray(0, 2).toString()).toBe("PK");
        expect(bytes.includes(Buffer.from("t2f_overview.png"))).toBe(true);
        if (extension === "_results.zip") {
          for (const entry of [
            "mri/t1n.nii",
            "mri/t1c.nii.gz",
            "mri/t2w.nii.gz",
            "mri/t2f.nii.gz",
            "report.pdf",
            "result.json",
            "segmentation.nii.gz",
          ])
            expect(bytes.includes(Buffer.from(entry))).toBe(true);
        }
      }
    }
    await page.screenshot({
      path: testInfo.outputPath("completed-export.png"),
      fullPage: true,
    });
    await page
      .getByRole("button", { name: "Phân tích lại", exact: true })
      .click();
    await expect(bundleLink).not.toHaveAttribute(
      "href",
      `/api/jobs/${jobId}/bundle`,
    );
    await expect(bundleLink).toBeVisible({ timeout: 90_000 });
    const history = page.getByLabel("Lịch sử phân tích");
    await expect(history.locator("option")).toHaveCount(2);
    await history.selectOption(jobId);
    await expect(bundleLink).toHaveAttribute(
      "href",
      `/api/jobs/${jobId}/bundle`,
    );
    await expect(
      page.getByRole("link", { name: /Báo cáo PDF/ }),
    ).toHaveAttribute("href", `/api/jobs/${jobId}/artifacts/report`);
  });
  expect(errors).toEqual([]);
});

test("system and mobile upload remain usable without presentation text", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Hệ thống", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Trạng thái hệ thống" }),
  ).toBeVisible();
  await expect(page.getByText("Ca demo", { exact: true })).toHaveCount(0);
  await expect(page.locator('a[href="/docs"]')).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("link", { name: /BrainTumor/ }).click();
  await page.getByRole("button", { name: "Thêm ca MRI", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Thêm ca MRI mới" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("obsolete API documentation returns users to the MRI workspace", async ({
  page,
}) => {
  await page.goto("/docs");
  await expect(page).toHaveURL("http://127.0.0.1:8086/");
  await page.getByRole("button", { name: /Thông tin dự án/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.locator('a[href="/docs"]')).toHaveCount(0);
  expect((await page.request.get("/openapi.json")).status()).toBe(404);
});
