export const MAX_UPLOAD_BODY = 10 * 1024 * 1024 + 256 * 1024;

export async function boundedFormData(request: Request): Promise<FormData> {
  const declared = request.headers.get("content-length");
  if (declared && (!/^\d+$/.test(declared) || Number(declared) > MAX_UPLOAD_BODY)) {
    throw new RangeError("Upload request too large");
  }
  const reader = request.body?.getReader();
  if (!reader) throw new TypeError("Missing body");
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      if (request.signal.aborted) throw new Error("Request aborted");
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_UPLOAD_BODY) throw new RangeError("Upload request too large");
      chunks.push(value);
    }
  } catch (error) {
    await reader.cancel().catch(() => undefined);
    throw error;
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new Response(bytes, { headers: { "content-type": request.headers.get("content-type") || "" } }).formData();
}
