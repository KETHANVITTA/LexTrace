import { request } from "@playwright/test";

export const ADMIN = { email: "admin@e2e.test", password: "admin-password-1" };

// The first account on a fresh database is the admin. Register it before any test runs.
export default async function globalSetup() {
  const api = await request.newContext({ baseURL: "http://localhost:8000" });
  const r = await api.post("/api/auth/register", { data: ADMIN });
  if (r.status() !== 201 && r.status() !== 409) throw new Error(`could not create the admin account: ${r.status()}`);
  await api.dispose();
}
