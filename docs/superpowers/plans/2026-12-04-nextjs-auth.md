# In-app Next.js Authentication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace CloudHike Auth (and Google/GitHub sign-in) with email + password authentication and admin/member authorization built into the Next.js app, with admin-managed accounts.

**Architecture:** Passwords are hashed with Node `scrypt`. Sessions are rows in a new `sessions` table keyed by the SHA-256 of a random token kept in an HTTP-only cookie. `lib/session.ts` stays the data access layer (`getSession`, `requireUser`, plus a new `requireAdmin`), so existing callers don't change. Pure rules (password, email, lockout, admin guards) live in import-free modules tested with `node --test`.

**Tech Stack:** Next 16 App Router (Server Actions, `proxy.ts`), Drizzle ORM + postgres-js, Node 24 `crypto` and `node:test` (TypeScript type stripping), shadcn/base-ui components in `components/ui/*`.

**Spec:** `docs/superpowers/specs/2026-12-04-nextjs-auth-design.md` (read it first; this plan argues from it).

## Global Constraints

- No public sign-up and no third-party sign-in. The only way to create a user is an admin action, `npm run create-admin`, or the dev setup wizard.
- Password rule: at least **8** characters, at most **128**.
- scrypt: 16-byte salt, 64-byte key, N=2^15, r=8, p=1; stored as `scrypt$<N>$<r>$<p>$<saltB64>$<hashB64>`.
- Session: 32 random bytes as base64url in cookie `session_token` (`lib/auth-constants.ts`), DB id = SHA-256 hex of the token, lifetime **7 days**, sliding when less than half is left. Cookie: `httpOnly`, `secure` in production, `sameSite: "lax"`, `path: "/"`.
- Lockout: **5** wrong passwords → locked for **15 minutes**.
- One sign-in error for unknown email, wrong password and disabled account: `Email or password is incorrect.` Locked: `Too many attempts. Try again in a few minutes.`
- Roles: `"admin" | "member"`. An admin can't disable, delete or demote themselves, and there is always at least one active admin.
- Every admin Server Action calls `requireAdmin()` itself.
- Don't reintroduce any plan, pricing or token-cap logic (billing was removed, see spec "Builds on").
- Read the relevant guide in `node_modules/next/dist/docs/` before writing Next-specific code (AGENTS.md).
- New `.ts` files that the tests or `scripts/create-admin.ts` import must use only relative imports with `.ts` extensions (no `@/` alias) and no TS-only runtime syntax (enums, parameter properties), because they run under plain Node.
- Commit only the files you touched (`git add <paths>`). **Never `git commit -a`**: other work may be in the tree.

## Review Focus

1. **Email case and spaces.** `Ada@Acme.com ` at sign-in must match an account created as `ada@acme.com`. Pinned by `normalizeEmail` tests (Task 1) and used by every lookup and insert.
2. **Last admin.** Demoting, disabling or deleting the only active admin, including when another admin exists but is disabled, must be refused. Pinned by `checkUserChange` tests (Task 1).
3. **Stale cookie after disable/delete/reset.** A request that still carries the old cookie must be treated as signed out at once, both in pages and in API routes. Pinned by the manual check in Task 9, and by `getSession` joining on `users.disabledAt is null` (Task 3).
4. **User with a temporary password calling API routes directly** (skipping the redirect) must get 401, not data. Pinned by `getSession()` returning `null` while `mustChangePassword` is true (Task 3), and checked manually in Task 9.
5. **A disabled user's one-time schedule fires while they are disabled.** The run is skipped and the schedule row is left untouched, not marked finished. Pinned in Task 7.

---

### Task 0: Precondition: billing removal is committed

- [ ] **Step 1:** Run `git status --short`. The billing removal described in the spec ("Builds on") touches `db/schema.ts`, `components/settings/settings-nav.tsx`, `components/dashboard/app-sidebar.tsx`, `.env.example`, `CLAUDE.md` and others. If those files still show as modified or deleted, **stop and ask the user** to commit that work first. Don't commit it yourself.
- [ ] **Step 2:** Confirm `db/schema.ts` `users` has no `plan` column and `lib/plans.ts` doesn't exist.

### Task 1: Pure auth rules + test runner

**Files:**
- Modify: `package.json` (add `"test": "node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test \"lib/**/*.test.ts\""`)
- Modify: `tsconfig.json` (add `"allowImportingTsExtensions": true`, valid because `noEmit` is set)
- Create: `lib/auth/password.ts`, `lib/auth/password.test.ts`
- Create: `lib/auth/policy.ts`, `lib/auth/policy.test.ts`

**Interfaces (Produces):**
- `password.ts`:
  - `hashPassword(plain: string): Promise<string>`
  - `verifyPassword(plain: string, stored: string): Promise<boolean>` returns false (never throws) for a malformed `stored`.
  - `DUMMY_PASSWORD_HASH: string`, a valid hash of a random value, used for constant-time misses.
  - `passwordProblem(plain: string): string | null` returns `"Use at least 8 characters."`, `"Use at most 128 characters."` or `null`.
  - `generatePassword(): string`, 16 chars from an unambiguous alphabet (no `0O1lI`), built with `crypto.randomInt`.
- `policy.ts` (no imports):
  - `type Role = "admin" | "member"`
  - `normalizeEmail(raw: string): string` trims and lowercases.
  - `MAX_FAILED_SIGN_INS = 5`, `LOCK_MS = 15 * 60_000`
  - `afterFailedSignIn(failed: number, now: Date): { failedSignIns: number; lockedUntil: Date | null }` returns `{failed+1, null}` below 5, and `{0, now+LOCK_MS}` on reaching 5.
  - `isLocked(lockedUntil: Date | null, now: Date): boolean`
  - `type UserChange = "demote" | "disable" | "delete" | "promote" | "enable" | "reset-password"`
  - `checkUserChange(input: { actorId: string; target: { id: string; role: Role; disabled: boolean }; change: UserChange; activeAdminCount: number }): string | null` returns a user-facing refusal or `null`.

- [ ] **Step 1: Write the failing tests**

`lib/auth/password.test.ts`:
- `hashPassword` output matches `/^scrypt\$32768\$8\$1\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+$/`, and two hashes of the same password differ.
- `verifyPassword("correct horse", await hashPassword("correct horse")) === true`, a wrong password → `false`, `verifyPassword("x", "garbage") === false`, `verifyPassword("x", DUMMY_PASSWORD_HASH) === false`.
- `passwordProblem("1234567")` → `"Use at least 8 characters."`; `passwordProblem("12345678")` → `null`; `passwordProblem("a".repeat(129))` → `"Use at most 128 characters."`.
- `generatePassword()` has length 16, matches `/^[^0O1lI]+$/`, and passes `passwordProblem`.

`lib/auth/policy.test.ts`:
- `normalizeEmail("  Ada@Acme.COM ")` → `"ada@acme.com"`.
- `afterFailedSignIn(3, now)` → `{ failedSignIns: 4, lockedUntil: null }`; `afterFailedSignIn(4, now)` → `{ failedSignIns: 0, lockedUntil: new Date(now.getTime() + 15*60_000) }`.
- `isLocked(new Date(now.getTime()+1), now) === true`, `isLocked(now, now) === false`, `isLocked(null, now) === false`.
- `checkUserChange`: actor === target with `demote` / `disable` / `delete` → each a non-null string. The target is the only active admin (`activeAdminCount: 1`, target admin, not disabled) with `demote` / `disable` / `delete` and a different actor → non-null. Same with `activeAdminCount: 2` → `null`. `reset-password` on yourself → `null`. Member target with `disable`, `activeAdminCount: 1` → `null`.

- [ ] **Step 2:** Run `npm test` and check it FAILS (modules not found).
- [ ] **Step 3:** Implement both modules. scrypt is called through `promisify(scrypt)` with `maxmem: 64 * 1024 * 1024`; comparison uses `timingSafeEqual` after checking lengths match.
- [ ] **Step 4:** Run `npm test` and check it PASSES. Also run `npx tsc --noEmit`, which should show no new errors.
- [ ] **Step 5: Commit** `package.json tsconfig.json lib/auth/password*.ts lib/auth/policy*.ts`, using `feat(auth): password hashing and auth rules`.

### Task 2: Schema + data reset

**Files:**
- Modify: `db/schema.ts` (`users`, new `sessions`, comment on `users`)
- Create: `lib/auth/tokens.ts`, `lib/auth/tokens.test.ts`

**Interfaces (Produces):**
- `users` columns as in the spec "Data model": `id` text PK `$defaultFn(() => crypto.randomUUID())`, `name` notNull, `email` notNull unique, `image`, `passwordHash` notNull, `role` text notNull default `"member"`, `mustChangePassword` boolean notNull default true, `disabledAt` timestamptz, `failedSignIns` integer notNull default 0, `lockedUntil` timestamptz, `createdAt`, `updatedAt`, `lastSignInAt` (nullable, no default). `emailVerified` removed.
- `sessions`: `id` text PK, `userId` text notNull → `users.id` cascade, `createdAt` default now, `expiresAt` notNull; `index("sessions_user_id_idx").on(userId)`.
- Export types `User = typeof users.$inferSelect`, `Session = typeof sessions.$inferSelect`.
- `tokens.ts`: `newSessionToken(): string` (32 bytes base64url), `hashToken(token: string): string` (SHA-256 hex).

- [ ] **Step 1:** Failing test `tokens.test.ts`: the token matches `/^[A-Za-z0-9_-]{43}$/`, two tokens differ, `hashToken("abc")` equals `"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"`.
- [ ] **Step 2:** Run `npm test` and check it FAILS. Implement it, run again and check it PASSES.
- [ ] **Step 3:** Edit `db/schema.ts`. Run `npx tsc --noEmit`. Errors are now expected only in the auth files that Tasks 3–4 replace (`lib/users.ts`, `app/(auth)/actions.ts`, the workspace layout). Write them down and don't fix them here.
- [ ] **Step 4: Ask the user for explicit confirmation** before wiping. Say: "This deletes every user and all their data in the database at DATABASE_URL." Only after a yes: first print every `job_schedule_ids` value from `widgets` and `agent_schedules` (these CloudHike Jobs schedules become orphans; give the list to the user so they can delete them in the CloudHike Jobs dashboard, since they otherwise just get `skipped`). Then run `TRUNCATE users CASCADE` through a one-off `node --input-type=module` script that uses `postgres(process.env.DIRECT_URL ?? process.env.DATABASE_URL)` (env loaded with `process.loadEnvFile(".env.local")`). Then run `npm run db:push`. Expected: `users` reshaped and `sessions` created, with no drop prompts for other tables.
- [ ] **Step 5: Commit** `db/schema.ts lib/auth/tokens*.ts`, using `feat(auth): users and sessions schema`.

### Task 3: Sessions, users and the data access layer

**Files:**
- Create: `lib/auth/sessions.ts`, `lib/auth/users.ts`
- Rewrite: `lib/session.ts`
- Delete: `lib/users.ts`

**Interfaces:**
- Consumes: Task 1 and Task 2 exports.
- Produces, `lib/auth/sessions.ts` (uses `@/db`):
  - `SESSION_DAYS = 7`
  - `createSession(userId: string): Promise<{ token: string; expiresAt: Date }>` also deletes that user's expired rows.
  - `findSession(token: string): Promise<{ session: Session; user: User } | null>` returns null when expired or the user is disabled, and slides `expiresAt` when less than 3.5 days are left.
  - `deleteSession(token: string): Promise<void>`
  - `revokeUserSessions(userId: string, exceptToken?: string): Promise<void>`
- Produces, `lib/auth/users.ts` (uses `@/db`):
  - `type AuthUser = { id: string; email: string; name: string; image: string | null; role: Role; mustChangePassword: boolean }`
  - `toAuthUser(user: User): AuthUser`
  - `findUserByEmail(email: string): Promise<User | undefined>` normalizes the email first.
  - `createUser(input: { name: string; email: string; password: string; role: Role; mustChangePassword: boolean }): Promise<User>` validates with `passwordProblem`, and throws `UserInputError` (exported class) with `"An account with this email already exists."` on a unique conflict.
  - `countUsers(): Promise<number>`, `countActiveAdmins(): Promise<number>`
  - `isUserActive(userId: string): Promise<boolean>` returns false when the user is missing or disabled.
- Produces, `lib/session.ts`:
  - `setSessionCookie(token: string, expiresAt: Date)`, `clearSessionCookie()`, and re-exports `SESSION_COOKIE`.
  - `getSessionAllowingPasswordChange = cache(async (): Promise<{ user: AuthUser } | null>)`
  - `getSession = cache(async (): Promise<{ user: AuthUser } | null>)` returns null when `mustChangePassword` is set.
  - `requireUser(): Promise<AuthUser>` with no session → `redirect("/sign-in")`, and must-change → `redirect("/change-password")`.
  - `requireAdmin(): Promise<AuthUser>` with role ≠ admin → `notFound()`.

- [ ] **Step 1:** Implement the three modules. `findSession` joins `sessions` with `users` in one query (`innerJoin`, `where id = hashToken(token) and expiresAt > now and users.disabledAt is null`).
- [ ] **Step 2:** Run `npx tsc --noEmit`. The remaining errors should only be in `app/(auth)/actions.ts`, the `lib/cloudhike-auth.ts` importers and `lib/social-urls.ts` (Task 4).
- [ ] **Step 3: Commit** `lib/auth/sessions.ts lib/auth/users.ts lib/session.ts lib/users.ts`, using `feat(auth): database sessions and data access layer`.

### Task 4: Sign-in / sign-out, remove CloudHike Auth

**Files:**
- Rewrite: `app/(auth)/actions.ts` (keep only `signInAction`, `signOutAction`, and export `AuthFormState`)
- Rewrite: `components/auth/auth-form.tsx` (sign-in only, with a `noAccountsYet: boolean` prop)
- Modify: `app/(auth)/sign-in/page.tsx` (no social URLs; pass `noAccountsYet={(await countUsers()) === 0}`)
- Modify: `app/(auth)/layout.tsx` (`getSessionAllowingPasswordChange`: a must-change user → `/change-password`, otherwise → `/dashboard`; copy `"Google, GitHub or email sign-in"` → `"Accounts managed by your team's admin"`; update the build-time comment, since AUTH_URL is gone)
- Modify: `proxy.ts` (configured check `process.env.DATABASE_URL`; matcher `["/dashboard/:path*", "/sign-in", "/change-password"]`; cookie check for `/dashboard` and `/change-password`)
- Modify: `app/page.tsx` (signed-out primary CTA `"/sign-in"` with label `"Sign in"`; footer links drop `"Create account"`; update the line 82 comment)
- Modify: `lib/setup/status.ts` (`CORE_KEYS = ["DATABASE_URL"]`; remove `backend.auth`)
- Delete: `app/(auth)/sign-up/`, `app/auth/callback/`, `components/auth/social-callback.tsx`, `lib/cloudhike-auth.ts`, `lib/social-urls.ts`

**Interfaces:**
- Consumes: Task 3 (`findUserByEmail`, `createSession`, `setSessionCookie`, `deleteSession`, `clearSessionCookie`), Task 1 (`verifyPassword`, `DUMMY_PASSWORD_HASH`, `afterFailedSignIn`, `isLocked`, `normalizeEmail`).
- `signInAction(_: AuthFormState, form: FormData): Promise<AuthFormState>`: if locked, return the locked message without verifying. Unknown user → `verifyPassword(pw, DUMMY_PASSWORD_HASH)`, then the generic error. A wrong password or a disabled user gives the generic error; on a wrong password store `afterFailedSignIn`. On success reset `failedSignIns`/`lockedUntil`, set `lastSignInAt`, create the session and set the cookie, then `redirect(user.mustChangePassword ? "/change-password" : "/dashboard")`.
- Auth form copy: heading `"Welcome back"`, subtitle `"Sign in to pick up where your agents left off."`, under the button `"Accounts are created by your administrator."`. If `noAccountsYet`, show a hint box: `No accounts yet. Run npm run create-admin in a terminal.`
- `lib/setup/status.ts`: `isAppConfigured()` is still used by `app/page.tsx` and `(auth)/layout.tsx`, so keep its name. The setup wizard's use of `status.backend.auth` gets fixed in Task 8. Until then, change `components/setup/setup-wizard.tsx` lines 53 and 257 to use `status.backend.database` alone so it compiles.

- [ ] **Step 1:** Make the edits and deletions above. Then run `git grep -n -E "cloudhike-auth|social-urls|sign-up|AUTH_URL|AUTH_PUBLISHABLE|AUTH_SECRET|syncUser|completeSocialSignIn" -- app components lib proxy.ts`. Expected: no hits, except the setup wizard's sign-up button and copy (Task 8) and `app/setup/actions.ts` (Task 8).
- [ ] **Step 2:** Run `npx tsc --noEmit`. Expected: clean.
- [ ] **Step 3:** Manual check with `npm run dev`. Insert a test admin with a one-off `node --input-type=module` script that imports `./lib/auth/password.ts` and `./db/schema.ts` (Task 8 later turns this into `npm run create-admin`). Then:
  - a wrong password 5 times → locked message
  - `/sign-up` → 404
  - sign in → `/dashboard`
  - sign out → `/sign-in`
  - `/dashboard` with no cookie → `/sign-in`
- [ ] **Step 4: Commit** all touched and deleted paths, using `feat(auth): in-app sign-in, remove CloudHike Auth and social sign-in`.

### Task 5: Forced and self-service password change

**Files:**
- Create: `app/change-password/page.tsx`, `app/change-password/actions.ts`, `components/auth/change-password-form.tsx`
- Create: `app/dashboard/(workspace)/settings/account/page.tsx`
- Modify: `components/settings/settings-nav.tsx` (add `{ href: "/dashboard/settings/account", label: "Account" }`)

**Interfaces:**
- `changePasswordAction(_: ChangePasswordState, form: FormData): Promise<ChangePasswordState>` with `type ChangePasswordState = { error?: string; message?: string }`, reading `current`, `next`, `confirm`, and a hidden `from` (`"forced" | "settings"`).
  - Uses `getSessionAllowingPasswordChange()`; no session → `redirect("/sign-in")`.
  - Errors: wrong current → `"Your current password is incorrect."`; `passwordProblem(next)`; next ≠ confirm → `"The new passwords don't match."`; next === current → `"Choose a password you haven't used here."`
  - On success: save the hash, set `mustChangePassword=false` and `updatedAt`, and `revokeUserSessions(user.id, currentToken)`. Then `forced` → `redirect("/dashboard")`, `settings` → `{ message: "Password changed. You're signed out everywhere else." }`.
- `app/change-password/page.tsx`: renders with the same split layout look as `(auth)/layout.tsx`. Extract the showcase `<aside>` into `components/auth/auth-showcase.tsx` and use it from both, so the markup isn't duplicated. No session → `/sign-in`. If the user isn't required to change, it still works (voluntary), with a "Back to dashboard" link.
- Settings → Account page: shows name and email (read-only) and the same form with `from="settings"`.

- [ ] **Step 1:** Implement. Run `npx tsc --noEmit`.
- [ ] **Step 2:** Manual check:
  - a user with `mustChangePassword=true` signs in → `/change-password`
  - `/dashboard` and `fetch("/api/widgets")` → redirect and 401
  - change password → `/dashboard`
  - a second browser session for the same user is signed out
- [ ] **Step 3: Commit**, using `feat(auth): forced and self-service password change`.

### Task 6: Admin user management

**Files:**
- Create: `lib/auth/delete-user.ts`
- Modify: `lib/apps/composio.ts` (add `disconnectAllApps`)
- Create: `app/dashboard/(workspace)/settings/users/page.tsx`, `app/dashboard/(workspace)/settings/users/actions.ts`
- Create: `components/settings/users-table.tsx`, `components/settings/add-user-dialog.tsx` (client)
- Modify: `components/settings/settings-nav.tsx` (`SettingsNav({ isAdmin }: { isAdmin: boolean })`, with the Users tab `/dashboard/settings/users` only when true)
- Modify: `app/dashboard/(workspace)/settings/layout.tsx` (async; `const user = await requireUser()`; pass `isAdmin={user.role === "admin"}`; subtitle `"Your usage, your account and, for admins, the people who can sign in."`)

**Interfaces:**
- Consumes: `requireAdmin`, `createUser`, `UserInputError`, `countActiveAdmins`, `revokeUserSessions`, `hashPassword`, `passwordProblem`, `generatePassword`, `checkUserChange`, `deleteOwnedAgent` (`lib/agents-delete.ts`), `deleteJobSchedules` (`lib/schedules/sync.ts`).
- `disconnectAllApps(userId: string): Promise<void>` in `composio.ts`: if `!areAppsAvailable()`, return. Otherwise list with `connectedAccounts.list({ userIds: [userId], limit: 100, cursor })` (no toolkit filter, and **including** disabled accounts), paging up to `MAX_PAGES`, then delete each. Errors propagate.
- `deleteUser(userId: string): Promise<{ warnings: string[] }>` in `delete-user.ts`:
  1. For each of the user's agents, `deleteOwnedAgent(userId, agent.id)`.
  2. Collect `jobScheduleIds` from any remaining `widgets`/`agentSchedules` rows of the user and `deleteJobSchedules`. Expected empty, since widgets and schedules belong to agents, but this keeps it safe.
  3. `disconnectAllApps(userId)`.
  4. `db.delete(users)`.

  Each of steps 1–3 is wrapped: a failure pushes a warning (`"Couldn't remove their connected apps."`, `"Couldn't remove a cloud browser login."`, `"Couldn't remove a scheduled job."`), is logged with `logAppsFailure` or `console.error` (name and status only), and the next step still runs. Step 4 always runs.
- Server Actions (each starts with `const admin = await requireAdmin()`; each returns `{ ok: true; warnings?: string[]; password?: string } | { ok: false; error: string }` and calls `revalidatePath("/dashboard/settings/users")`):
  - `addUserAction({ name, email, role, password })`: `mustChangePassword: true`.
  - `resetPasswordAction(userId, password)`: set the hash and `mustChangePassword=true`, and revoke sessions.
  - `setRoleAction(userId, role)`: revoke sessions.
  - `setDisabledAction(userId, disabled)`: set `disabledAt`; revoke sessions when disabling.
  - `deleteUserAction(userId)` → `deleteUser`.

  Every action except add loads the target and calls `checkUserChange` with `countActiveAdmins()` before writing.
- Page: `requireAdmin()`. Table columns are Name, Email, Role, Status (`Active` / `Disabled` / `Must change password`) and Last sign-in (`date-fns` `formatDistanceToNow`, or `"Never"`). Row actions sit in a dropdown, and the actor's own row has no destructive items. The add/reset dialog has a password field with **Generate**, which calls `generatePasswordAction(): Promise<string>` (in the same `actions.ts`, starts with `requireAdmin()`, returns `generatePassword()`; `node:crypto` can't run in the browser), and shows the password once with a copy button. The delete confirmation uses `alert-dialog` with the text: `Delete {name}? Their dashboards, agents, widgets, app connections and saved browser logins are deleted too. This can't be undone.` Warnings show as a toast (`components/ui/toast.tsx`).

- [ ] **Step 1:** Implement `disconnectAllApps` and `deleteUser`. Run `npx tsc --noEmit`.
- [ ] **Step 2:** Implement the actions, page and components. Run `npx tsc --noEmit`.
- [ ] **Step 3:** Manual check as admin:
  - add a member → they sign in and are forced to change
  - reset their password → their open session ends
  - make them admin, then member
  - try to demote, disable or delete yourself → refused
  - as a member, `/dashboard/settings/users` → 404, and the Users tab is hidden
  - calling `setRoleAction` from a member session (devtools) → 404 or error, nothing changes
- [ ] **Step 4: Commit**, using `feat(auth): admin user management`.

### Task 7: Disabled users' background work is skipped

**Files:**
- Modify: `app/api/jobs/scheduled-task/route.ts`, `app/api/jobs/widget-refresh/route.ts`, `app/api/jobs/agent-tasks/route.ts`

**Interfaces:** Consumes `isUserActive(userId)` (Task 3).

- [ ] **Step 1:** In `scheduled-task`, right after the `schedule` null/status check and **before** `fireScheduleFromJobs` (so a one-time schedule isn't marked finished): `if (!(await isUserActive(schedule.userId))) return Response.json({ skipped: true, reason: "user_disabled" });`. Do the same in `widget-refresh` before `claimWidgetUpdate`, using `widget.userId`.
- [ ] **Step 2:** In `agent-tasks`, right after `claimTask`: if `!(await isUserActive(task.userId))`, `await finishTask(task.id, { error: "Skipped: this account is disabled." })` and return `{ skipped: true, reason: "user_disabled" }`.
- [ ] **Step 3:** Run `npx tsc --noEmit`. Manual check, if Jobs is reachable via `JOBS_TARGET_URL`: disable a member who has a widget on a 5-minute schedule → the run is skipped (the response body appears in the CloudHike Jobs run log) → re-enable → the next run updates the widget. Without Jobs, state that this check was not run.
- [ ] **Step 4: Commit**, using `feat(auth): skip background work for disabled users`.

### Task 8: First admin: script, setup wizard

**Files:**
- Create: `scripts/create-admin.ts`
- Modify: `package.json` (`"create-admin": "node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON scripts/create-admin.ts"`)
- Modify: `app/setup/actions.ts`, `components/setup/setup-wizard.tsx`, `lib/setup/status.ts` (`SetupStatus.hasAdmin`; `readSetupStatus(connected, connectAvailable, hasAdmin)`)

**Interfaces:**
- `scripts/create-admin.ts` (plain Node, relative `.ts` imports only):
  - Loads `.env.local` then `.env` with `process.loadEnvFile` inside try/catch.
  - Needs `DATABASE_URL`, otherwise exits 1 with `DATABASE_URL isn't set.`
  - Builds its own client: `drizzle({ client: postgres(url, { prepare: false }), schema })` with `import * as schema from "../db/schema.ts"`.
  - Takes `--name`, `--email`, and optional `--password` flags (`node:util` `parseArgs`). Missing name or email → prompt (`node:readline/promises`). Missing password → `generatePassword()`, printed once.
  - Runs `passwordProblem` and `normalizeEmail`.
  - If the email exists, asks `Promote this account to admin and set this password? (y/N)`; on yes updates role, hash, `mustChangePassword=false` and `disabledAt=null`. Otherwise inserts an admin with `mustChangePassword=false`.
  - Prints `Admin ready: <email>`, closes the client and exits 0.
- `app/setup/actions.ts`:
  - `deployServicesAction` deploys `["postgres", "jobs"]` or `["postgres"]`.
  - `saveCloudhikeEnvAction` requires only `DATABASE_URL` (message: `"The project's database isn't ready yet. Try again in a moment."`).
  - New `createFirstAdminAction(input: { name: string; email: string; password: string }): Promise<Result<object>>` runs `guard()`, refuses when `countActiveAdmins() > 0` (`"An admin already exists. Sign in instead."`), then `createUser({ ...input, role: "admin", mustChangePassword: false })`.
  - `SetupStatus` gets `hasAdmin: boolean` (set in `getSetupStatusAction` via `countActiveAdmins()`, wrapped in try/catch → false).
- `setup-wizard.tsx`:
  - Copy: `Postgres for your data and Jobs for scheduled agent runs.`, deploy label `Deploy Postgres and Jobs` / `Deploy Postgres`, `.env.local already has a database.`
  - New `AdminStep` between `ApiKeysStep` and `FinishStep`, shown when `backendReady && !status.hasAdmin`, with name, email and password fields.
  - `FinishStep`: remove the CloudHike Auth "Sites users can return to" text, and the button goes to `/sign-in` labelled `Sign in`.
  - `backendReady = status.backend.database`.

- [ ] **Step 1:** Implement the script. Run `npm run create-admin -- --name "Test Admin" --email Test@Example.com --password "longenough1"`. Expected: `Admin ready: test@example.com`, and signing in with that account works with no forced change. Run it again with the same email → the promote prompt.
- [ ] **Step 2:** Implement the setup changes. Run `npx tsc --noEmit`. Then run `git grep -n -E "\"auth\"|AUTH_URL|sign-up|Sites users can return" -- app components lib`. Expected: no hits.
- [ ] **Step 3: Commit**, using `feat(auth): create-admin script and setup wizard admin step`.

### Task 9: Docs, env, full verification

**Files:**
- Modify: `.env.example` (remove the `# CloudHike.dev Auth` block; replace the `DATABASE_URL`/`DIRECT_URL` values with `postgresql://USER:PASSWORD@HOST:PORT/DB?sslmode=require` and `JOBS_API_KEY` with an empty value; add `# First admin: npm run create-admin` near the top). Edit in place and keep any other existing changes.
- Modify: `.env` (not tracked) and `.env.local` if present: remove the `AUTH_*` lines.
- Modify: `CLAUDE.md`: stack (no CloudHike Auth; in-app auth), env list, the file map (`lib/auth/*`, `lib/session.ts`, `app/change-password`, `settings/account`, `settings/users`, `scripts/create-admin.ts`; remove the deleted files), the CloudHike Auth checklist item, and a changelog line `2026-12-04 — In-app auth: ...`.
- Modify: `README.md`, `PROJECT_SETUP.md`: replace sign-up/Google/GitHub/CloudHike Auth instructions with `npm run create-admin`.

- [ ] **Step 1:** Make the edits. Then run `git grep -n -i -E "cloudhike auth|AUTH_URL|AUTH_PUBLISHABLE|AUTH_SECRET|google sign|github sign|sign-up" -- . ":!docs/superpowers" ":!package-lock.json"`. Expected: no hits, except unrelated `lib/agent-runtime/tools/browser.ts` example text.
- [ ] **Step 2:** Run `npm test` (PASS), `npx tsc --noEmit` (clean) and `npm run build` (succeeds with `AUTH_*` unset).
- [ ] **Step 3:** Full manual walkthrough from the spec ("Left to the builder → Verification"):
  1. create-admin
  2. sign in
  3. add a member
  4. the member signs in and is forced to change their password
  5. the member's API call before changing → 401
  6. disable the member → their open tab gets 401 on the next action
  7. re-enable
  8. delete the member → the user and their agents are gone; with Composio configured, their connections are gone in the Composio dashboard
  9. a member can't reach admin pages or actions
  10. try to remove the last admin → refused

  Report any step that couldn't run, and why.
- [ ] **Step 4: Commit**, using `docs: in-app auth replaces CloudHike Auth`. Then tell the user to (a) rotate the database password and Jobs key in CloudHike, since the old values are in git history, and (b) delete the project's Auth service in the CloudHike dashboard.
