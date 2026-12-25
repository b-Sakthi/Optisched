"use client";

import { ClerkProvider, UserButton, useAuth as useClerkAuth } from "@clerk/nextjs";
import { LogOut } from "lucide-react";
import { useState } from "react";
import { setTokenProvider } from "./api";
import { AUTH_MODE } from "./auth-mode";

type Auth = { getToken: () => Promise<string | null>; userId: string | null | undefined };

let cached: { token: string | null; until: number } | null = null;

async function getLocalToken(): Promise<string | null> {
  if (cached && cached.until > Date.now()) return cached.token;
  const response = await fetch("/api/auth/session", { cache: "no-store" });
  const token = response.ok ? ((await response.json()).token as string | null) : null;
  cached = { token, until: Date.now() + 60_000 };
  return token;
}

function useLocalAuth(): Auth {
  return { getToken: getLocalToken, userId: "local" };
}

/** Same shape in both modes, so components never need to know which one is active. */
export const useAuth: () => Auth =
  AUTH_MODE === "clerk" ? (useClerkAuth as unknown as () => Auth) : useLocalAuth;

function TokenBridge({ children }: { children: React.ReactNode }) {
  const { getToken } = useAuth();
  setTokenProvider(getToken);
  return children;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  if (AUTH_MODE === "clerk") {
    return (
      <ClerkProvider>
        <TokenBridge>{children}</TokenBridge>
      </ClerkProvider>
    );
  }
  return <TokenBridge>{children}</TokenBridge>;
}

export async function signInLocally(email: string, password: string): Promise<string> {
  const response = await fetch("/api/auth/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "Sign-in failed. Try again.");
  cached = null;
  return body.target ?? "/";
}

export function AccountMenu() {
  const [leaving, setLeaving] = useState(false);
  if (AUTH_MODE === "clerk") {
    return (
      <UserButton
        appearance={{ elements: { userButtonAvatarBox: "h-8 w-8 ring-1 ring-slate-200" } }}
      />
    );
  }
  return (
    <button
      type="button"
      disabled={leaving}
      onClick={async () => {
        setLeaving(true);
        await fetch("/api/auth/session", { method: "DELETE" });
        window.location.href = "/sign-in";
      }}
      className="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
    >
      <LogOut className="h-4 w-4" aria-hidden />
      <span className="hidden sm:inline">Sign out</span>
      <span className="sr-only sm:hidden">Sign out</span>
    </button>
  );
}
