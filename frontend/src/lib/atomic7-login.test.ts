// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createContext, runInContext } from "node:vm";
import ts from "typescript";
import { describe, it } from "vitest";

const modes = [
  "success", "admin", "wrong_identity", "foreign_chat", "missing_cookie",
  "wrong_me", "initial_status", "click_failure", "response_timeout",
] as const;
type Mode = (typeof modes)[number];
type Phase = { account: string; phase: string; status?: number; stage?: string };
type Reply = {
  url: () => string; status: () => number; ok: () => boolean;
  json: () => Promise<unknown>; request: () => { method: () => string };
};
type Request = { url: () => string; method: () => string; failure: () => null };
type Observer = {
  predicate: (reply: Reply) => boolean;
  resolve: (reply: Reply) => void;
  reject: (error: Error) => void;
};
const base = "http://localhost:18701";
const ownedDirectory = "/owned/agentforge-atomic7-seam";
const source = readFileSync(new URL("../../e2e-connected/demo.connected.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  reportDiagnostics: true,
});

// Fixed labels only: assertion failures never serialize helper inputs/errors/objects.
function check(condition: unknown, label: string): asserts condition {
  if (!condition) throw new Error(`login seam: ${label}`);
}

async function execute(mode: Mode) {
  check(!compiled.diagnostics?.some((item) => item.category === ts.DiagnosticCategory.Error), "transpile failed");
  const state = {
    handlers: new Map<string, Set<(request: Request) => void>>(),
    observers: [] as Observer[], order: [] as string[], records: [] as Phase[],
    url: `${base}/login`, closed: false, clicks: 0, posts: 0, responses: 0, identityGets: 0,
    emailFilled: false, passwordFilled: false,
  };
  const user = {
    id: "synthetic-id",
    email: mode === "wrong_identity" ? "other@example.com" : "atomic7-owner@example.com",
    role: mode === "admin" ? "admin" : "user",
  };
  const reply = (route: string, status: number, data: unknown, method = "GET", origin = base): Reply => ({
    url: () => origin + route, status: () => status, ok: () => status >= 200 && status < 300,
    json: async () => data, request: () => ({ method: () => method }),
  });
  const deliver = (response: Reply) => {
    for (const observer of state.observers) if (observer.predicate(response)) observer.resolve(response);
  };
  const locator = (kind: "heading" | "email" | "password" | "submit") => ({
    kind,
    fill: async (value: string) => {
      check(kind === "email" || kind === "password", "unexpected fill target");
      if (kind === "email") {
        check(value === "atomic7-owner@example.com", "synthetic email fill");
        state.emailFilled = true;
      } else {
        check(value.length > 0, "password fill");
        state.passwordFilled = true;
      }
    },
    click: async () => {
      check(kind === "submit" && state.emailFilled && state.passwordFilled, "form preparation");
      check(state.order.includes("observe:login") && state.handlers.get("request")?.size === 1,
        "observers registered before click");
      state.clicks++;
      state.order.push("click");
      if (mode === "click_failure") {
        for (const observer of state.observers) observer.reject(new Error("page.waitForResponse: Target page, context or browser has been closed"));
        throw new Error("locator.click: Timeout 12000ms exceeded");
      }
      state.posts++;
      state.order.push("post");
      const request = { url: () => `${base}/api/auth/login`, method: () => "POST", failure: () => null };
      for (const handler of state.handlers.get("request") ?? []) handler(request);
      if (mode === "response_timeout") {
        for (const observer of state.observers) observer.reject(new Error("page.waitForResponse: Timeout 12000ms exceeded"));
        return;
      }
      state.url = mode === "foreign_chat" ? "http://outside.invalid/chat" : `${base}/chat`;
      state.responses++;
      deliver(reply("/api/auth/login", 200, { user }, "POST"));
    },
  });
  const page = {
    url: () => state.url,
    locator: (selector: string) => { check(selector === "h1", "heading selector"); return locator("heading"); },
    getByLabel: (label: RegExp) => locator(label.test("Email") ? "email" : "password"),
    getByRole: (role: string) => { check(role === "button", "submit selector"); return locator("submit"); },
    on: (name: string, handler: (request: Request) => void) => {
      state.order.push(`listen:${name}`);
      if (!state.handlers.has(name)) state.handlers.set(name, new Set());
      state.handlers.get(name)!.add(handler);
    },
    off: (name: string, handler: (request: Request) => void) => { state.handlers.get(name)?.delete(handler); },
    waitForResponse: (predicate: (response: Reply) => boolean, options: { timeout: number }) => {
      check(options.timeout === 12000, "bounded response observation");
      const initial = predicate(reply("/api/auth/me", 401, {}));
      const route = initial ? "/api/auth/me" : "/api/auth/login";
      const method = initial ? "GET" : "POST";
      check(predicate(reply(route, 200, {}, method)), "expected response predicate");
      check(!predicate(reply(route, 200, {}, method, "http://outside.invalid")), "reject foreign response origin");
      check(!predicate(reply(route, 200, {}, initial ? "POST" : "GET")), "reject wrong response method");
      check(!predicate(reply(`${route}?unexpected=1`, 200, {}, method)), "reject response query");
      state.order.push(initial ? "observe:initial" : "observe:login");
      return new Promise<Reply>((resolve, reject) => state.observers.push({ predicate, resolve, reject }));
    },
    goto: async (route: string) => {
      check(route === "/login" && state.order[0] === "observe:initial", "observer before navigation");
      state.order.push("navigate");
      deliver(reply("/api/auth/me", mode === "initial_status" ? 200 : 401, {}));
      return reply("/login", 200, {});
    },
    request: {
      get: async (route: string, options: { maxRedirects: number; timeout: number }) => {
        check(route === "/api/auth/me" && options.maxRedirects === 0 && options.timeout === 12000,
          "same-origin bounded identity GET");
        state.identityGets++;
        return reply("/api/auth/me", 200, { ...user, id: mode === "wrong_me" ? "other-id" : user.id });
      },
    },
  };
  const context = {
    newPage: async () => page,
    cookies: async (origin: string) => {
      check(origin === base, "cookie origin");
      return mode === "missing_cookie" ? [] : [{ name: "access_token", httpOnly: true }];
    },
    close: async () => { state.closed = true; },
  };
  const browser = { newContext: async (options: { baseURL: string }) => {
    check(options.baseURL === base, "browser context origin"); return context;
  } };
  const helperExpect = (actual: unknown) => ({
    toBe: (expected: unknown) => check(Object.is(actual, expected), "helper scalar assertion"),
    not: { toBeNull: () => check(actual !== null, "document response") },
    toHaveURL: async (expected: string) => check(actual === page && page.url() === expected, "exact chat URL"),
    toHaveText: async (expected: string) => check((actual as { kind: string }).kind === "heading"
      && expected === "Sign in to your workspace.", "login heading"),
    toBeVisible: async () => check(["email", "password"].includes((actual as { kind: string }).kind), "visible login field"),
    toBeEnabled: async () => check((actual as { kind: string }).kind === "submit", "enabled submit"),
  });
  const ignoreRegistration = () => {};
  const test = Object.assign(ignoreRegistration, {
    describe: { configure: ignoreRegistration }, beforeAll: ignoreRegistration, afterAll: ignoreRegistration,
  });
  const sandbox = {
    exports: {} as { runLogin: (instance: typeof browser, role: "owner") => Promise<typeof page> },
    Error, URL, Date, process: { env: { ATOMIC7_DEMO_DIR: ownedDirectory } },
    require: (name: string) => {
      if (name === "@playwright/test") return { expect: helperExpect, test };
      if (name === "node:path") return { join };
      if (name === "node:fs/promises") return { writeFile: async () => { throw new Error("login seam: unexpected business execution"); } };
      if (name === "node:fs") return { writeFileSync: (path: string, text: string) => {
        check(path === join(ownedDirectory, "authentication.json") && text.length <= 32768, "bounded evidence write");
        const snapshot = JSON.parse(text) as { version: number; records: Phase[] };
        check(snapshot.version === 1 && snapshot.records.length <= 96, "evidence shape");
        state.records = snapshot.records;
      } };
      throw new Error("login seam: unexpected module");
    },
  };
  createContext(sandbox);
  runInContext(`${compiled.outputText}\nexports.runLogin = login;`, sandbox, { timeout: 1000 });
  let succeeded = false;
  try {
    succeeded = (await sandbox.exports.runLogin(browser, "owner")) === page;
  } catch { /* The helper error stays inside the seam; only fixed contract checks escape. */ }
  await new Promise<void>((resolve) => setImmediate(resolve));
  return { state, succeeded };
}

describe("Atomic 7 real login helper", () => {
  it.each(modes)("%s", async (mode) => {
    const { state, succeeded } = await execute(mode);
    check(succeeded === (mode === "success"), "unexpected outcome");
    check(state.order[0] === "observe:initial" && state.order[1] === "navigate", "initial observer order");
    const phases = new Set(state.records.map((record) => record.phase));
    check(phases.has("NAVIGATION"), "completed navigation");
    check(state.records.every((record) => record.account === "OWNER"), "fixed account label");
    check([...state.handlers.values()].every((handlers) => handlers.size === 0), "listeners detached");
    const submitted = mode !== "initial_status";
    check(state.clicks === (submitted ? 1 : 0), "single click attempt");
    check(state.posts === (submitted && mode !== "click_failure" ? 1 : 0), "actual POST count");
    check(state.responses === (submitted && !["click_failure", "response_timeout"].includes(mode) ? 1 : 0), "actual response count");
    check(state.identityGets === (["success", "wrong_me"].includes(mode) ? 1 : 0), "identity GET count");
    if (submitted) {
      const click = state.order.indexOf("click");
      check(state.order.indexOf("observe:login") < click && state.order.indexOf("listen:request") < click
        && state.order.indexOf("listen:requestfailed") < click, "POST observers before submission");
      check(state.records.some((record) => record.phase === "CLIENT_INITIALIZED" && record.status === 401), "initial 401");
    }
    if (state.responses) check(state.records.some((record) => record.phase === "LOGIN_RESPONSE" && record.status === 200), "numeric login status");
    if (mode === "success") {
      check(!state.closed && !phases.has("FAILED"), "successful context retained");
      for (const phase of ["CLIENT_INITIALIZED", "FORM_READY", "SUBMIT_ACTION", "POST_REQUEST", "LOGIN_RESPONSE",
        "IDENTITY_VERIFIED", "CHAT_NAVIGATION", "HTTPONLY_COOKIE", "ME_RESPONSE", "AUTHENTICATED_ME"])
        check(phases.has(phase), "required success phase");
      check(state.records.some((record) => record.phase === "AUTHENTICATED_ME" && record.status === 200), "verified authenticated status");
    } else {
      const stages: Record<Exclude<Mode, "success">, string> = {
        admin: "IDENTITY_VERIFIED", wrong_identity: "IDENTITY_VERIFIED", foreign_chat: "CHAT_NAVIGATION",
        missing_cookie: "HTTPONLY_COOKIE", wrong_me: "AUTHENTICATED_ME", initial_status: "CLIENT_INITIALIZED",
        click_failure: "SUBMIT_ACTION", response_timeout: "LOGIN_RESPONSE",
      };
      check(state.closed && !phases.has("AUTHENTICATED_ME"), "failed context closed without success");
      check(state.records.some((record) => record.phase === "FAILED" && record.stage === stages[mode]), "actual failed stage");
    }
  });
});
