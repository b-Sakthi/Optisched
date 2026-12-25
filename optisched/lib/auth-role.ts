import { auth, currentUser } from "@clerk/nextjs/server";
import { cookies } from "next/headers";
import { AUTH_MODE, SERVER_API_URL, SESSION_COOKIE } from "./auth-mode";

export type UserRole = "admin" | "faculty" | "student";

export type CurrentAuthProfile = {
  userId: string;
  role: UserRole;
  email: string | null;
  name: string | null;
  facultyId: number | null;
};

type ApiProfile = {
  user_id: string;
  role: UserRole;
  email: string | null;
  name: string | null;
  faculty_id: number | null;
};

/** The API is the only place that decides roles; pages and API can never disagree. */
async function askApi(token: string): Promise<ApiProfile | null> {
  try {
    const response = await fetch(`${SERVER_API_URL}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

export async function getServerUserProfile(): Promise<CurrentAuthProfile | null> {
  if (AUTH_MODE === "local") {
    const token = (await cookies()).get(SESSION_COOKIE)?.value;
    const profile = token ? await askApi(token) : null;
    if (!profile) return null;
    return {
      userId: profile.user_id,
      role: profile.role,
      email: profile.email,
      name: profile.name ?? profile.email?.split("@")[0] ?? "User",
      facultyId: profile.faculty_id,
    };
  }

  const { userId, getToken } = await auth();
  if (!userId) return null;
  const token = await getToken();
  const [user, profile] = await Promise.all([currentUser(), token ? askApi(token) : null]);
  const email =
    user?.emailAddresses.find((e) => e.id === user.primaryEmailAddressId)?.emailAddress ?? null;
  const metadataRole = String(user?.publicMetadata?.role ?? "").toLowerCase();
  // If the API is down, only a role set by an administrator in Clerk is trusted.
  const role: UserRole =
    profile?.role ??
    (metadataRole === "admin" || metadataRole === "faculty" ? metadataRole : "student");
  return {
    userId,
    role,
    email: email ?? profile?.email ?? null,
    name:
      [user?.firstName, user?.lastName].filter(Boolean).join(" ") ||
      profile?.name ||
      email?.split("@")[0] ||
      "User",
    facultyId: profile?.faculty_id ?? null,
  };
}
