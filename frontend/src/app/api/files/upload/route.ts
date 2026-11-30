import { NextRequest, NextResponse } from "next/server";

import { boundedFormData } from "@/lib/upload-request";

const BACKEND_URL = process.env.BACKEND_URL || "http://localhost:8000";

export async function POST(request: NextRequest) {
  try {
    const accessToken = request.cookies.get("access_token")?.value;
    if (!accessToken) {
      return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
    }

    const origin = request.headers.get("origin");
    if (request.headers.get("sec-fetch-site") === "cross-site" || (origin && origin !== request.nextUrl.origin)) {
      return NextResponse.json({ detail: "Cross-site request rejected" }, { status: 403 });
    }
    const formData = await boundedFormData(request);
    if (Array.from(formData.keys()).some((key) => key !== "file") || formData.getAll("file").length !== 1) {
      return NextResponse.json({ detail: "Expected one file" }, { status: 422 });
    }
    const file = formData.get("file");
    if (!file || typeof file === "string" || file.size > 10 * 1024 * 1024) {
      return NextResponse.json({ detail: "Invalid or oversized file" }, { status: 413 });
    }

    const response = await fetch(`${BACKEND_URL}/api/v1/files/upload`, {
      method: "POST",
      signal: request.signal,
      redirect: "error",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: formData,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Upload failed" }));
      return NextResponse.json(error, { status: response.status });
    }

    const data = await response.json();
    return NextResponse.json(data, { status: 201 });
  } catch (error) {
    if (error instanceof RangeError) return NextResponse.json({ detail: "Upload request too large" }, { status: 413 });
    return NextResponse.json({ detail: "Internal server error" }, { status: 500 });
  }
}
