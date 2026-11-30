import { db, users } from "@/db";
import type { AuthUser } from "@/lib/cloudhike-auth";

/** Insert the user on first sign-in, refresh profile + lastSignInAt afterwards. */
export async function syncUser(authUser: AuthUser) {
  const now = new Date();
  const profile = {
    name: authUser.name ?? null,
    email: authUser.email,
    image: authUser.image ?? null,
    emailVerified: authUser.emailVerified ?? false,
  };

  const [row] = await db
    .insert(users)
    .values({ id: authUser.id, ...profile, lastSignInAt: now })
    .onConflictDoUpdate({
      target: users.id,
      set: { ...profile, updatedAt: now, lastSignInAt: now },
    })
    .returning();

  return row;
}
