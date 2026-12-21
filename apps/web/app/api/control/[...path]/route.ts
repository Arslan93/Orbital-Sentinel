import { NextRequest, NextResponse } from "next/server";
import { authorized, sameOrigin } from "@/lib/control-auth";

export const dynamic = "force-dynamic";

function allowed(method: string, path: string): boolean {
  if (method === "POST" && /^scenario\/(start|pause|reset)$/.test(path)) return true;
  if (method === "POST" && path === "link/control") return true;
  if (method === "PUT" && (path === "link/config" || path === "conjunctions/config")) return true;
  return method === "POST" && /^conjunctions\/[a-zA-Z0-9_-]+\/ack$/.test(path);
}

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const path = (await context.params).path.join("/");
  const headers = { "Cache-Control": "no-store" };
  if (!allowed(request.method, path)) return NextResponse.json({ error: "Unknown control route" }, { status: 404, headers });
  if (!sameOrigin(request)) return NextResponse.json({ error: "Invalid request origin" }, { status: 403, headers });
  if (!authorized(request)) return NextResponse.json({ error: "Operator authentication required" }, { status: 401, headers });
  const token = process.env.DEMO_CONTROL_TOKEN;
  if (!token) return NextResponse.json({ error: "Operator access is not configured" }, { status: 503, headers });
  const apiBase = (process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");
  const target = new URL(`${apiBase}/api/${path}`);
  if (path === "scenario/start" && request.nextUrl.searchParams.has("stop_at_sim_s")) {
    target.searchParams.set("stop_at_sim_s", request.nextUrl.searchParams.get("stop_at_sim_s") ?? "");
  }
  try {
    const body = request.method === "PUT" || path === "link/control" ? await request.text() : undefined;
    const response = await fetch(target, {
      method: request.method, cache: "no-store",
      headers: { Authorization: `Bearer ${token}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body,
    });
    return new NextResponse(await response.text(), {
      status: response.status,
      headers: { ...headers, "Content-Type": response.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return NextResponse.json({ error: "Mission API unavailable" }, { status: 502, headers });
  }
}

export const POST = proxy;
export const PUT = proxy;
