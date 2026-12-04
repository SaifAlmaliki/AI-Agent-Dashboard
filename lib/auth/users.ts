import { and, count, eq, isNull } from "drizzle-orm";
import { db, users, type User } from "@/db";
import { hashPassword, passwordProblem } from "@/lib/auth/password";
import { normalizeEmail, type Role } from "@/lib/auth/policy";

export type AuthUser = {
  id: string;
  email: string;
  name: string;
  image: string | null;
  role: Role;
  mustChangePassword: boolean;
};

export class UserInputError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "UserInputError";
  }
}

export function toAuthUser(user: User): AuthUser {
  return {
    id: user.id,
    email: user.email,
    name: user.name,
    image: user.image,
    role: user.role,
    mustChangePassword: user.mustChangePassword,
  };
}

export async function findUserByEmail(email: string): Promise<User | undefined> {
  const [user] = await db
    .select()
    .from(users)
    .where(eq(users.email, normalizeEmail(email)))
    .limit(1);
  return user;
}

function isUniqueViolation(err: unknown): boolean {
  const e = err as { code?: string; cause?: { code?: string } } | null;
  return e?.code === "23505" || e?.cause?.code === "23505";
}

export async function createUser(input: {
  name: string;
  email: string;
  password: string;
  role: Role;
  mustChangePassword: boolean;
}): Promise<User> {
  const problem = passwordProblem(input.password);
  if (problem) throw new UserInputError(problem);

  const passwordHash = await hashPassword(input.password);
  try {
    const [user] = await db
      .insert(users)
      .values({
        name: input.name.trim(),
        email: normalizeEmail(input.email),
        passwordHash,
        role: input.role,
        mustChangePassword: input.mustChangePassword,
      })
      .returning();
    return user;
  } catch (err) {
    if (isUniqueViolation(err)) {
      throw new UserInputError("An account with this email already exists.");
    }
    throw err;
  }
}

export async function countUsers(): Promise<number> {
  const [row] = await db.select({ n: count() }).from(users);
  return row.n;
}

export async function countActiveAdmins(): Promise<number> {
  const [row] = await db
    .select({ n: count() })
    .from(users)
    .where(and(eq(users.role, "admin"), isNull(users.disabledAt)));
  return row.n;
}

export async function isUserActive(userId: string): Promise<boolean> {
  const [user] = await db
    .select({ disabledAt: users.disabledAt })
    .from(users)
    .where(eq(users.id, userId))
    .limit(1);
  return !!user && user.disabledAt === null;
}
