import { createHmac, timingSafeEqual } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

export const CONTROL_COOKIE = "orbital_control";
const SESSION_SECONDS = 60 * 60 * 4;

function token(): string {
  return process.env.DEMO_CONTROL_TOKEN ?? "";
}

function signature(expires: string): string {
  return createHmac("sha256", token()).update(`orbital-sentinel:v1:${expires}`).digest("hex");
}

export function secureEqual(left: string, right: string): boolean {
  const a = Buffer.from(left);
  const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

export function sameOrigin(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  if (origin === null) return request.headers.get("sec-fetch-site") !== "cross-site";
  const host = request.headers.get("host");
  const protocol = request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol.replace(":", "");
  return host !== null && origin === `${protocol}://${host}`;
}

export function authorized(request: NextRequest): boolean {
  if (!token()) return false;
  const [version, expires, mac] = (request.cookies.get(CONTROL_COOKIE)?.value ?? "").split(".");
  if (version !== "v1" || !expires || !mac || !/^\d+$/.test(expires)) return false;
  if (Number(expires) <= Math.floor(Date.now() / 1000)) return false;
  return secureEqual(mac, signature(expires));
}

export function setControlCookie(response: NextResponse, request: NextRequest): void {
  const expires = String(Math.floor(Date.now() / 1000) + SESSION_SECONDS);
  response.cookies.set(CONTROL_COOKIE, `v1.${expires}.${signature(expires)}`, {
    httpOnly: true, sameSite: "strict", secure: request.headers.get("x-forwarded-proto") === "https" || request.nextUrl.protocol === "https:",
    path: "/api/control", maxAge: SESSION_SECONDS,
  });
}

export function clearControlCookie(response: NextResponse): void {
  response.cookies.set(CONTROL_COOKIE, "", { httpOnly: true, sameSite: "strict", path: "/api/control", maxAge: 0 });
}
