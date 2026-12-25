import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { AUTH_MODE, SERVER_API_URL, SESSION_COOKIE } from "@/lib/auth-mode";

const HOURS = 12;

function disabled() {
  return NextResponse.json({ error: "Local sign-in is not enabled." }, { status: 404 });
}

/** Sign in: the password goes to the API once; the browser keeps an httpOnly cookie. */
export async function POST(request: NextRequest) {
  if (AUTH_MODE !== "local") return disabled();
  const { email, password } = await request.json().catch(() => ({}));
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { error: "The OptiSched server is not reachable. Check that the backend is running." },
      { status: 503 },
    );
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      response.status === 422
        ? "Enter a valid email address and a password of at least 8 characters."
        : (body.detail ?? "Sign-in failed. Try again.");
    return NextResponse.json({ error: message }, { status: response.status });
  }
  if (!body.access_token) {
    return NextResponse.json(
      { error: "The server uses Clerk sign-in. Set AUTH_MODE=local in backend/.env to sign in here." },
      { status: 409 },
    );
  }
  (await cookies()).set(SESSION_COOKIE, body.access_token, {
    httpOnly: true,
    sameSite: "strict",
    // Behind a reverse proxy the browser's protocol is in the forwarded header
    secure: (request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol).startsWith("https"),
    path: "/",
    maxAge: HOURS * 3600,
  });
  return NextResponse.json({ target: body.target_dashboard });
}

/** The session token for API calls. Same-origin only, because the cookie is SameSite=Strict. */
export async function GET() {
  if (AUTH_MODE !== "local") return disabled();
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return NextResponse.json({ token }, { headers: { "Cache-Control": "no-store" } });
}

export async function DELETE() {
  (await cookies()).delete(SESSION_COOKIE);
  return NextResponse.json({ ok: true });
}
