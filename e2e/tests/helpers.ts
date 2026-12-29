import { expect, Page } from "@playwright/test";
import * as path from "path";

export const fixture = (name: string) => path.join(__dirname, "..", "fixtures", name);
export const uniqueEmail = (tag: string) => `${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@e2e.test`;
export const PASSWORD = "e2e-password-1";

export async function createAccount(page: Page, email: string) {
  await page.goto("/");
  await page.getByRole("button", { name: "Need an account? Create one" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

export async function upload(page: Page, file: string) {
  await page.getByTestId("file-input").setInputFiles(fixture(file));
  await expect(page.getByRole("button", { name: new RegExp("^" + file.replace(".", "\\.")) })).toBeVisible();
  // wait until the document has been read and can be asked about
  await expect(page.getByLabel("Question")).toBeVisible({ timeout: 20_000 });
}

export async function ask(page: Page, question: string) {
  await page.getByLabel("Question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}
