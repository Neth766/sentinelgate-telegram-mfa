/**
 * Browser end-to-end tests against a real backend in dev_outbox mode.
 * Telegram is replaced only at the transport layer (local outbox); every
 * update still flows through the server's real update-processing pipeline.
 */
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "e2e correct horse battery";
const DEMO_PASSWORD = process.env.SG_E2E_DEMO_PASSWORD ?? "Demo-Passphrase-2026";
const SHOTS = "../docs/screenshots";
const uid = Date.now().toString(36);

async function outboxCode(page: Page, chatId: number, after = 0): Promise<string> {
  for (let i = 0; i < 40; i++) {
    const r = await page.request.get(`/api/dev/outbox?chat_id=${chatId}`);
    const msgs = (await r.json()).messages as { id: number; text: string }[];
    for (const m of msgs) {
      const found = m.id > after && m.text.match(/<code>(\d{6})<\/code>/);
      if (found) return found[1];
    }
    await page.waitForTimeout(250);
  }
  throw new Error(`no code for chat ${chatId}`);
}

async function lastMessageId(page: Page, chatId: number) {
  const msgs = (await (await page.request.get(`/api/dev/outbox?chat_id=${chatId}`)).json()).messages;
  return msgs.length ? msgs[0].id : 0;
}

async function typeCode(page: Page, code: string, label = "Verification code") {
  await page.getByRole("textbox", { name: `${label} digit 1` }).fill(code);
}

function trackConsole(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => {
    // 4xx responses during negative tests are expected network events, not app errors.
    if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  return errors;
}

async function setSimUser(page: Page, id: number) {
  await page.addInitScript((v) => sessionStorage.setItem("sg-sim-telegram-id", String(v)), id);
  await page.reload();
}

async function login(page: Page, username: string, password: string, tgId: number) {
  await page.goto("/login");
  const before = await lastMessageId(page, tgId);
  await page.getByLabel("Username or email").fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Enter verification code" })).toBeVisible();
  await typeCode(page, await outboxCode(page, tgId, before));
  await expect(page).toHaveURL(/\/app$/);
}

test.describe.serial("user lifecycle", () => {
  const username = `e2e.${uid}`;
  const tgId = 8_000_000 + Math.floor(Math.random() * 99_999);
  let recovery: string[] = [];

  test("landing page", async ({ page }) => {
    const errors = trackConsole(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Second-factor authentication");
    await page.screenshot({ path: `${SHOTS}/01-landing.png` });
    expect(errors).toEqual([]);
  });

  test("register validates input", async ({ page }) => {
    await page.goto("/register");
    await page.getByLabel("Username").fill("Bad Name!");
    await page.getByLabel("Email").fill("not-an-email");
    await page.getByLabel("Password", { exact: true }).fill("password1234");
    await page.getByLabel("Confirm password").fill("password1234");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("too common")).toBeVisible();
    await expect(page.getByText("3-32 characters")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/02-register-validation.png` });
  });

  test("register, link Telegram and save recovery codes", async ({ page }) => {
    const errors = trackConsole(page);
    await page.goto("/register");
    await setSimUser(page, tgId);
    await page.getByLabel("Username").fill(username);
    await page.getByLabel("Email").fill(`${username}@example.test`);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByLabel("Confirm password").fill(PASSWORD);
    await page.getByRole("button", { name: "Create account" }).click();

    await expect(page).toHaveURL(/\/setup\/telegram/);
    // Enrollment sessions cannot reach the app.
    await page.goto("/app");
    await expect(page).toHaveURL(/\/setup\/telegram/);
    await page.screenshot({ path: `${SHOTS}/03-link-wizard-start.png` });

    await page.getByRole("button", { name: "Generate linking link" }).click();
    await expect(page.getByText("Waiting for Telegram")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/04-link-wizard-open-bot.png` });
    await page.getByRole("button", { name: "Open in simulator" }).click();

    await expect(page.getByText("Is this your Telegram account?")).toBeVisible({ timeout: 15_000 });
    await page.screenshot({ path: `${SHOTS}/05-link-wizard-confirm.png` });
    await typeCode(page, await outboxCode(page, tgId), "Link confirmation code");

    await expect(page.getByTestId("recovery-codes")).toBeVisible();
    const codes = await page.getByTestId("recovery-codes").locator("li").allTextContents();
    recovery = codes.map((c, i) => c.trim().slice(String(i + 1).length).trim());
    expect(recovery.every((c) => /^[0-9A-Z]{5}-[0-9A-Z]{5}$/.test(c))).toBe(true);
    expect(recovery).toHaveLength(10);
    await page.getByRole("button", { name: "Close simulator" }).click();
    await page.screenshot({ path: `${SHOTS}/06-recovery-codes.png` });
    await page.getByLabel("I have saved these recovery codes").check();
    await page.getByRole("button", { name: "Continue to your account" }).click();
    await expect(page.getByRole("heading", { name: /Welcome back/ })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("sign in with Telegram OTP; wrong code shows remaining attempts", async ({ page }) => {
    const errors = trackConsole(page);
    await page.goto("/login");
    await page.getByLabel("Username or email").fill(username);
    await page.getByLabel("Password", { exact: true }).fill("definitely wrong pass");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByRole("alert")).toContainText("incorrect");
    await page.screenshot({ path: `${SHOTS}/07-login-error.png` });

    const before = await lastMessageId(page, tgId);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByRole("heading", { name: "Enter verification code" })).toBeVisible();
    const code = await outboxCode(page, tgId, before);
    await typeCode(page, code === "000000" ? "111111" : "000000");
    await expect(page.getByText(/attempts remaining/)).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/08-verify-wrong-code.png` });
    await typeCode(page, code);
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByText("Security posture")).toBeVisible();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${SHOTS}/09-security-overview.png` });
    expect(errors).toEqual([]);
  });

  test("deny from Telegram blocks the sign-in", async ({ page }) => {
    await setSimUserAndLogin(page);
    async function setSimUserAndLogin(p: Page) {
      await p.goto("/login");
      await setSimUser(p, tgId);
      await p.getByLabel("Username or email").fill(username);
      await p.getByLabel("Password", { exact: true }).fill(PASSWORD);
      await p.getByRole("button", { name: "Continue" }).click();
      await expect(p.getByRole("heading", { name: "Enter verification code" })).toBeVisible();
    }
    await page.getByRole("button", { name: "Open developer Telegram simulator" }).click();
    await page.getByRole("button", { name: /Deny — this wasn't me/ }).last().click();
    await expect(page.getByRole("heading", { name: "Sign-in denied" })).toBeVisible({ timeout: 10_000 });
    await page.screenshot({ path: `${SHOTS}/10-signin-denied.png` });
  });

  test("recovery code sign-in, sessions, activity, notifications", async ({ page }) => {
    const errors = trackConsole(page);
    await page.goto("/login");
    await page.getByLabel("Username or email").fill(username);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Use a recovery code" }).click();
    await page.getByLabel("Recovery code").fill(recovery[0]);
    await page.getByRole("button", { name: "Sign in with recovery code" }).click();
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByText("Signed in with a recovery code")).toBeVisible();

    await page.getByRole("link", { name: "Sessions & devices" }).click();
    await expect(page.getByText("This session")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/11-sessions.png` });

    await page.getByRole("link", { name: "Login activity" }).click();
    await expect(page.getByText("Recovery code used").first()).toBeVisible();
    await page.getByRole("radio", { name: "Failed" }).click();
    await expect(page.getByText("Wrong password").first()).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/12-activity.png` });

    await page.getByRole("link", { name: /^Notifications/ }).first().click();
    await expect(page.getByText("Recovery code used to sign in")).toBeVisible();
    await page.getByRole("button", { name: "Mark all read" }).click();
    await page.screenshot({ path: `${SHOTS}/13-notifications.png` });

    await page.getByRole("link", { name: "Recovery" }).click();
    await expect(page.getByText("of 10 codes remaining")).toBeVisible();
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Telegram", exact: true }).click();
    await page.getByRole("button", { name: "Send test message" }).click();
    await expect(page.getByText("Test message sent")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/14-telegram-settings.png` });
    expect(errors).toEqual([]);
  });

  test("step-up re-authentication and password policy", async ({ page }) => {
    await login(page, username, PASSWORD, tgId);
    await page.getByRole("link", { name: "Password" }).click();
    await page.getByLabel("Current password").fill(PASSWORD);
    await page.getByLabel("New password", { exact: true }).fill("short");
    await page.getByLabel("Confirm new password").fill("short");
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText(/at least 12 characters/i).first()).toBeVisible();

    await page.getByRole("link", { name: "Recovery" }).click();
    await page.getByRole("button", { name: "Generate new codes" }).click();
    await page.getByRole("button", { name: "Generate new codes" }).last().click();
    await expect(page.getByTestId("recovery-codes")).toBeVisible();
  });
});

test.describe.serial("administrator", () => {
  test("admin console", async ({ page }) => {
    const errors = trackConsole(page);
    await login(page, "demo.admin", DEMO_PASSWORD, 990001);
    await page.getByRole("link", { name: "Security operations" }).click();
    await expect(page.getByText("Demonstration data present")).toBeVisible();
    await expect(page.getByText("Registered users")).toBeVisible();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/15-admin-overview.png` });

    await page.getByRole("link", { name: "Users" }).click();
    await page.getByLabel("Search username, email or name").fill("alice");
    await expect(page.getByRole("link", { name: "Open demo.alice" })).toBeVisible();
    await page.getByLabel("Search username, email or name").fill("");
    await page.screenshot({ path: `${SHOTS}/16-admin-users.png` });
    await page.getByLabel("Search username, email or name").fill("alice");
    await page.getByRole("link", { name: "Open demo.alice" }).click();
    await expect(page.getByRole("heading", { name: "demo.alice" })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/17-admin-user-detail.png` });

    // Unlink with reason; recent password sign-in counts as re-authentication.
    await page.getByRole("button", { name: "Unlink Telegram" }).click();
    await page.getByLabel("Reason (recorded in the audit log)").fill("E2E verified lost device request");
    await page.getByRole("button", { name: "Unlink Telegram" }).last().click();
    await expect(page.getByText("Telegram unlinked")).toBeVisible();

    await page.getByRole("link", { name: "Audit log" }).click();
    await page.getByLabel("Severity").selectOption("critical");
    await expect(page.locator("tbody").getByText("Telegram unlinked by admin").first()).toBeVisible();
    await page.getByRole("button", { name: "Toggle event details" }).first().click();
    await expect(page.getByText("E2E verified lost device request").first()).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/18-audit-log.png` });

    await page.getByRole("link", { name: "Configuration & health" }).click();
    await expect(page.getByRole("heading", { name: "System health" })).toBeVisible();
    await page.getByLabel("OTP attempts per code").fill("99");
    await expect(page.getByText("Allowed 3–10")).toHaveClass(/text-crit/);
    await page.getByLabel("OTP attempts per code").fill("4");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Security policy updated")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/19-admin-settings-health.png` });
    expect(errors).toEqual([]);
  });

  test("non-admin cannot reach admin pages", async ({ page }) => {
    await login(page, "demo.bob", DEMO_PASSWORD, 990003);
    await page.goto("/admin");
    await expect(page).toHaveURL(/\/app$/);
    const r = await page.request.get("/api/admin/overview");
    expect(r.status()).toBe(403);
  });
});

test.describe("responsive & theming", () => {
  test("mobile layout and light theme", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await login(page, "demo.bob", DEMO_PASSWORD, 990003);
    await expect(page.getByRole("button", { name: "Open menu" })).toBeVisible();
    const offenders = await page.evaluate(() => [...document.querySelectorAll("body *")]
      .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 1 && !el.closest(".overflow-x-auto"))
      .map((el) => `${el.tagName}.${(el.className || "").toString().slice(0, 60)}`).slice(0, 5));
    expect(offenders).toEqual([]);
    await page.screenshot({ path: `${SHOTS}/20-mobile-overview.png`, fullPage: true });
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.screenshot({ path: `${SHOTS}/21-mobile-menu.png` });
    await page.getByRole("button", { name: "Close menu" }).click();
    await page.getByRole("button", { name: /Switch to light theme/ }).click();
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${SHOTS}/22-light-theme.png` });
    await page.getByRole("button", { name: /Switch to dark theme/ }).click();
  });

  test("forgot password screen", async ({ page }) => {
    await page.goto("/forgot-password");
    await page.getByLabel("Username or email").fill("nobody-here");
    await page.getByRole("button", { name: "Send Telegram code" }).click();
    await expect(page.getByText("If this account exists")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/23-password-reset.png` });
  });
});
