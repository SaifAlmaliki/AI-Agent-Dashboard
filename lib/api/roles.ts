import type { components } from "./types.ts";

// Safe to import from client components: no runtime code beyond these constants.
export type Role = components["schemas"]["UserAdminOut"]["role"];

export const ROLES: readonly Role[] = ["operator", "engineer", "admin"];
export const ROLE_LABELS: Record<Role, string> = { operator: "Operator", engineer: "Engineer", admin: "Admin" };
