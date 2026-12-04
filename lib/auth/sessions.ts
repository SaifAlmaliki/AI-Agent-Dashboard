import { and, eq, gt, isNull, lt, ne } from "drizzle-orm";
import { db, sessions, users, type Session, type User } from "@/db";
import { hashToken, newSessionToken } from "@/lib/auth/tokens";

export const SESSION_DAYS = 7;
const DAY_MS = 24 * 60 * 60 * 1000;
const SESSION_MS = SESSION_DAYS * DAY_MS;
const SLIDE_BELOW_MS = SESSION_MS / 2;

export async function createSession(
  userId: string,
): Promise<{ token: string; expiresAt: Date }> {
  const now = new Date();
  const token = newSessionToken();
  const expiresAt = new Date(now.getTime() + SESSION_MS);

  await db
    .delete(sessions)
    .where(and(eq(sessions.userId, userId), lt(sessions.expiresAt, now)));
  await db
    .insert(sessions)
    .values({ id: hashToken(token), userId, createdAt: now, expiresAt });

  return { token, expiresAt };
}

export async function findSession(
  token: string,
): Promise<{ session: Session; user: User } | null> {
  const now = new Date();
  const [row] = await db
    .select({ session: sessions, user: users })
    .from(sessions)
    .innerJoin(users, eq(sessions.userId, users.id))
    .where(
      and(
        eq(sessions.id, hashToken(token)),
        gt(sessions.expiresAt, now),
        isNull(users.disabledAt),
      ),
    )
    .limit(1);
  if (!row) return null;

  if (row.session.expiresAt.getTime() - now.getTime() < SLIDE_BELOW_MS) {
    const expiresAt = new Date(now.getTime() + SESSION_MS);
    await db
      .update(sessions)
      .set({ expiresAt })
      .where(eq(sessions.id, row.session.id));
    return { session: { ...row.session, expiresAt }, user: row.user };
  }

  return row;
}

export async function deleteSession(token: string): Promise<void> {
  await db.delete(sessions).where(eq(sessions.id, hashToken(token)));
}

export async function revokeUserSessions(
  userId: string,
  exceptToken?: string,
): Promise<void> {
  await db
    .delete(sessions)
    .where(
      exceptToken
        ? and(eq(sessions.userId, userId), ne(sessions.id, hashToken(exceptToken)))
        : eq(sessions.userId, userId),
    );
}
