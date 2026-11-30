// @vitest-environment node
import { describe, expect, it } from "vitest";
import { boundedFormData, MAX_UPLOAD_BODY } from "./upload-request";

describe("bounded multipart uploads", () => {
  it("rejects excessive declared bytes", async () => {
    const request = new Request("http://test", { method: "POST", body: "x", headers: {
      "content-length": String(MAX_UPLOAD_BODY + 1),
    } });
    await expect(boundedFormData(request)).rejects.toBeInstanceOf(RangeError);
  });
  it("rejects streamed bytes independently of content length", async () => {
    const request = new Request("http://test", { method: "POST", body: new Uint8Array(MAX_UPLOAD_BODY + 1) });
    await expect(boundedFormData(request)).rejects.toBeInstanceOf(RangeError);
  });
  it("preserves multipart boundary and Unicode filename", async () => {
    const data = new FormData();
    data.append("file", new File(["safe"], "中文.txt", { type: "text/plain" }));
    const request = new Request("http://test", { method: "POST", body: data });
    const result = await boundedFormData(request);
    expect((result.get("file") as File).name).toBe("中文.txt");
  });
});
