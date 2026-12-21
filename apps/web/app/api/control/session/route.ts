import { NextRequest, NextResponse } from "next/server";
import { authorized, clearControlCookie, sameOrigin, secureEqual, setControlCookie } from "@/lib/control-auth";

export const dynamic = "force-dynamic";

const noStore = { "Cache-Control": "no-store" };

export async function GET(request: NextRequest) {
  return NextResponse.json({ authenticated: authorized(request) }, { headers: noStore });
}

export async function POST(request: NextRequest) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Invalid request origin" }, { status: 403, headers: noStore });
  const configured = process.env.DEMO_CONTROL_TOKEN ?? "";
  if (!configured) return NextResponse.json({ error: "Operator access is not configured" }, { status: 503, headers: noStore });
  const body = await request.json().catch(() => null);
  const supplied = body && typeof body.token === "string" ? body.token : "";
  if (!secureEqual(supplied, configured)) {
    return NextResponse.json({ error: "Invalid operator token" }, { status: 401, headers: noStore });
  }
  const response = NextResponse.json({ authenticated: true }, { headers: noStore });
  setControlCookie(response, request);
  return response;
}

export async function DELETE(request: NextRequest) {
  if (!sameOrigin(request)) return NextResponse.json({ error: "Invalid request origin" }, { status: 403, headers: noStore });
  const response = NextResponse.json({ authenticated: false }, { headers: noStore });
  clearControlCookie(response);
  return response;
}
