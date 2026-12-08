import { eq } from "drizzle-orm";
import { db, sessions } from "@/db";

/** Signs the user out everywhere. Goes with the users actions in Task 5. */
export async function revokeUserSessions(userId: string): Promise<void> {
  await db.delete(sessions).where(eq(sessions.userId, userId));
}
