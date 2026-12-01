import { expect, test, type APIResponse, type Browser, type Page, type Request, type Response } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";

const baseURL = "http://localhost:18701";
const content = "Grass carp growth is related to body length and body weight.";
const answer = "Grounded grass carp answer.";
const question = "What supports grass carp growth?";
const filename = "growth.txt";
const evidence: Record<string, string> = {};

type Identifier = { id: string };
type Source = { chunk_id: string; document_id: string };
type SearchHit = Source & { content: string };
type Workflow = Identifier & { workspace_id: string; revision: number; definition: unknown };
type Run = Identifier & {
  status: string; workflow_revision: number; definition_snapshot: unknown;
  node_outputs: Record<string, unknown>; output: unknown;
};
type Step = { node_id: string };
type Trace = { kind: string };

test.describe.configure({ mode: "serial" });

async function json<T>(response: Response | APIResponse, status: number): Promise<T> {
  expect(response.status(), new URL(response.url()).pathname).toBe(status);
  return (await response.json()) as T;
}

type AuthPhase = "NAVIGATION" | "CLIENT_INITIALIZED" | "FORM_READY" | "SUBMIT_ACTION"
  | "POST_REQUEST" | "LOGIN_RESPONSE" | "REQUEST_FAILED" | "IDENTITY_VERIFIED"
  | "CHAT_NAVIGATION" | "HTTPONLY_COOKIE" | "ME_RESPONSE" | "AUTHENTICATED_ME" | "FAILED";
type AuthRecord = {
  account: "OWNER" | "ADMIN" | "MEMBER"; phase: AuthPhase; elapsed_ms: number;
  status?: number; category?: string; stage?: AuthPhase;
};
type AuthUser = Identifier & { email: string; role: string };
const authentication: AuthRecord[] = [];
let evidenceWriteFailed = false;

function authFailure(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  const patterns: [string, RegExp][] = [
    ["PAGE_CLOSED", /Target page, context or browser has been closed|Browser (?:has been closed|closed)/],
    ["WAIT_RESPONSE_TIMEOUT", /page\.waitForResponse: Timeout \d+ms exceeded/],
    ["LOCATOR_ACTION_TIMEOUT", /locator\.[a-zA-Z]+: Timeout \d+ms exceeded/],
    ["LOCATOR_ACTION", /locator\.(?:click|fill|check|press):/],
    ["ASSERTION_FAILURE", /\bexpect(?:\(|\.)/],
    ["TEST_TIMEOUT", /Test timeout of \d+ms exceeded|Timeout \d+ms exceeded/],
  ];
  return patterns.find(([, pattern]) => pattern.test(message))?.[0] ?? "UNCLASSIFIED";
}

function settled<T>(promise: Promise<T>): Promise<PromiseSettledResult<T>> {
  // Attach rejection handling immediately, including before navigation/click can fail.
  return promise.then(
    (value) => ({ status: "fulfilled" as const, value }),
    (reason: unknown) => ({ status: "rejected" as const, reason }),
  );
}

async function login(browser: Browser, role: "owner" | "admin" | "member"): Promise<Page> {
  const account = role.toUpperCase() as AuthRecord["account"];
  const started = Date.now();
  let stage: AuthPhase = "NAVIGATION";
  const record = (phase: AuthPhase, details: Pick<AuthRecord, "status" | "category" | "stage"> = {}) => {
    if (authentication.length >= 96) { evidenceWriteFailed = true; return; }
    authentication.push({ account, phase, elapsed_ms: Math.min(310_000, Math.max(0, Date.now() - started)), ...details });
    try {
      writeFileSync(join(process.env.ATOMIC7_DEMO_DIR!, "authentication.json"), JSON.stringify({ version: 1, records: authentication }));
    } catch { evidenceWriteFailed = true; }
  };
  const context = await browser.newContext({ baseURL, locale: "en-US", acceptDownloads: true });
  const page = await context.newPage();
  let posts = 0;
  const isLogin = (request: Request) => request.url() === `${baseURL}/api/auth/login` && request.method() === "POST";
  const onRequest = (request: Request) => {
    if (isLogin(request)) { posts++; record("POST_REQUEST"); }
  };
  const onRequestFailed = (request: Request) => {
    if (!isLogin(request)) return;
    const error = request.failure()?.errorText ?? "";
    const category = ["ERR_CONNECTION_REFUSED", "ERR_CONNECTION_RESET", "ERR_ABORTED", "ERR_FAILED"]
      .find((name) => error === `net::${name}`) ?? "UNCLASSIFIED";
    record("REQUEST_FAILED", { category });
  };
  try {
    const initialization = settled(page.waitForResponse((res) =>
      res.url() === `${baseURL}/api/auth/me` && res.request().method() === "GET", { timeout: 12_000 },
    ));
    const navigation = await page.goto("/login", { waitUntil: "domcontentloaded" });
    expect(navigation, "Login navigation must return a document response").not.toBeNull();
    expect(navigation!.status(), "Login page HTTP status").toBe(200);
    const destination = new URL(page.url());
    expect(destination.origin).toBe(baseURL);
    expect(destination.pathname).toBe("/login");
    record("NAVIGATION");
    stage = "CLIENT_INITIALIZED";
    const initial = await initialization;
    if (initial.status === "rejected") throw initial.reason;
    expect(initial.value.status(), "Fresh-context authentication probe").toBe(401);
    record("CLIENT_INITIALIZED", { status: initial.value.status() });
    stage = "FORM_READY";
    await expect(page.locator("h1")).toHaveText("Sign in to your workspace.");
    await expect(page.getByLabel(/email/i)).toBeVisible();
    await expect(page.getByLabel(/password/i)).toBeVisible();
    const submit = page.getByRole("button", { name: /sign in|log in|login/i });
    await expect(submit).toBeEnabled();
    record("FORM_READY");
    await page.getByLabel(/email/i).fill(`atomic7-${role}@example.com`);
    await page.getByLabel(/password/i).fill("Atomic7Synthetic!72");
    page.on("request", onRequest);
    page.on("requestfailed", onRequestFailed);
    stage = "SUBMIT_ACTION";
    const loginResponse = settled(page.waitForResponse((res) =>
      res.url() === `${baseURL}/api/auth/login` && res.request().method() === "POST", { timeout: 12_000 },
    ).then((res) => { record("LOGIN_RESPONSE", { status: res.status() }); return res; }));
    const click = settled(submit.click().then(() => record("SUBMIT_ACTION")));
    const [clicked, received] = await Promise.all([click, loginResponse]);
    if (clicked.status === "rejected") throw clicked.reason;
    stage = "LOGIN_RESPONSE";
    if (received.status === "rejected") throw received.reason;
    expect(posts, "Exactly one real login POST").toBe(1);
    stage = "IDENTITY_VERIFIED";
    const signedIn = await json<{ user: AuthUser }>(received.value, 200);
    expect(signedIn.user.email === `atomic7-${role}@example.com` && signedIn.user.role === "user",
      "Expected ordinary synthetic account").toBe(true);
    expect(typeof signedIn.user.id === "string" && signedIn.user.id.length > 0,
      "Expected user identifier").toBe(true);
    record("IDENTITY_VERIFIED");
    stage = "CHAT_NAVIGATION";
    await expect(page).toHaveURL(`${baseURL}/chat`);
    record("CHAT_NAVIGATION");
    stage = "HTTPONLY_COOKIE";
    expect((await context.cookies(baseURL)).some((cookie) => cookie.name === "access_token" && cookie.httpOnly)).toBe(true);
    record("HTTPONLY_COOKIE");
    stage = "AUTHENTICATED_ME";
    const me = await page.request.get("/api/auth/me", { timeout: 12_000, maxRedirects: 0 });
    record("ME_RESPONSE", { status: me.status() });
    expect(me.url()).toBe(`${baseURL}/api/auth/me`);
    const identity = await json<AuthUser>(me, 200);
    expect(identity.id === signedIn.user.id && identity.email === `atomic7-${role}@example.com`
      && identity.role === "user", "Authenticated identity matches login").toBe(true);
    record("AUTHENTICATED_ME", { status: me.status() });
    expect(evidenceWriteFailed, "Authentication evidence persisted").toBe(false);
    return page;
  } catch (error) {
    record("FAILED", { stage, category: authFailure(error) });
    await context.close().catch(() => {});
    throw error;
  } finally {
    page.off("request", onRequest);
    page.off("requestfailed", onRequestFailed);
  }
}

let owner: Page;
let admin: Page;
let member: Page;
let knowledgePath: string;

test.beforeAll(async ({ browser }) => {
  owner = await login(browser, "owner");
  admin = await login(browser, "admin");
  member = await login(browser, "member");
});
test.afterAll(async () => {
  for (const page of [owner, admin, member]) if (page) await page.context().close();
});

function responseFor(page: Page, path: string, method = "POST") {
  return page.waitForResponse((response) =>
    new URL(response.url()).pathname === path && response.request().method() === method,
  );
}

function expectSource(source: Source | undefined) {
  expect(source).toMatchObject({
    chunk_id: evidence.chunk, document_id: evidence.document,
  });
}

test("Connected Knowledge lifecycle", async () => {
  await json(await owner.request.get("/api/health/ready"), 200);
  const workspace = await json<Identifier>(await owner.request.post("/api/workspaces", {
    data: { name: "Atomic 7 connected demo" },
  }), 201);
  evidence.workspace = workspace.id;
  const root = `/api/workspaces/${workspace.id}/knowledge-bases`;
  await owner.goto(`/knowledge?workspace_id=${workspace.id}`);
  const created = responseFor(owner, root);
  await owner.getByRole("button", { name: "Create knowledge base", exact: true }).click();
  const creation = owner.getByRole("dialog");
  await creation.getByLabel("Name", { exact: true }).fill("Connected grass carp knowledge");
  await creation.getByRole("button", { name: "Save", exact: true }).click();
  const base = await json<Identifier & { workspace_id: string }>(await created, 201);
  expect(base.workspace_id).toBe(workspace.id);
  evidence.knowledge = base.id;
  knowledgePath = `${root}/${base.id}`;
  await owner.getByRole("link", { name: "Connected grass carp knowledge", exact: true }).click();

  const uploaded = responseFor(owner, `${knowledgePath}/documents`);
  await owner.getByRole("button", { name: "Upload document", exact: true }).click();
  await owner.getByLabel("File", { exact: true }).setInputFiles({
    name: filename, mimeType: "text/plain", buffer: Buffer.from(content),
  });
  await owner.getByRole("dialog").getByRole("button", { name: "Upload document", exact: true }).click();
  const document = await json<Identifier>(await uploaded, 201);
  expect(document).toMatchObject({ filename, parse_status: "ready", knowledge_base_id: base.id, workspace_id: workspace.id });
  evidence.document = document.id;
  const docPath = `${knowledgePath}/documents/${document.id}`;
  await owner.getByRole("button", { name: filename, exact: true }).click();
  const detail = owner.getByRole("dialog", { name: "Document details" });
  await expect(detail.getByText("SHA-256", { exact: true })).toBeVisible();
  await detail.getByRole("button", { name: "Preview text", exact: true }).click();
  await expect(detail.locator("pre")).toHaveText(content);
  expect(await json(await owner.request.get(`${docPath}/content`), 200)).toMatchObject({ content });
  const downloadEvent = owner.waitForEvent("download");
  await detail.getByRole("button", { name: "Download original", exact: true }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe(filename);
  const bytes: Buffer[] = [];
  for await (const segment of await download.createReadStream()) bytes.push(Buffer.from(segment));
  expect(Buffer.concat(bytes)).toEqual(Buffer.from(content));

  const indexing = responseFor(owner, `${docPath}/index`);
  const panel = owner.getByRole("region", { name: "Index status", exact: true });
  await panel.getByRole("button", { name: "Build index", exact: true }).click();
  const job = await json<Identifier>(await indexing, 202);
  evidence.job = job.id;
  type Index = { active_generation_id: string | null; job_id: string; status: string; chunk_count: number };
  let index: Index | undefined;
  await expect.poll(async () => {
    index = await json<Index>(await owner.request.get(`${docPath}/index`), 200);
    return index.status;
  }, { timeout: 45_000 }).toBe("succeeded");
  expect(index).toMatchObject({ job_id: job.id, active_generation_id: expect.any(String) });
  expect(index?.chunk_count).toBeGreaterThan(0);
  evidence.generation = index!.active_generation_id!;
  await panel.getByRole("button", { name: "Refresh index status", exact: true }).click();
  await expect(panel).toContainText("A successful index is currently active.");
  await detail.press("Escape");

  await owner.getByLabel("Query", { exact: true }).fill("grass carp growth");
  const search = responseFor(owner, `${knowledgePath}/search`);
  await owner.getByRole("button", { name: "Search knowledge", exact: true }).click();
  const hits = await json<{ results: SearchHit[] }>(await search, 200);
  expect(hits.results).toHaveLength(1);
  evidence.chunk = hits.results[0]!.chunk_id;
  expectSource(hits.results[0]);
  expect(hits.results[0]?.content).toBe(content);
  await expect(owner.getByRole("region", { name: "Search results" })).toContainText(evidence.chunk);

  await owner.getByRole("tab", { name: "Ask knowledge", exact: true }).click();
  await owner.getByLabel("Question", { exact: true }).fill(question);
  const ask = responseFor(owner, `${knowledgePath}/ask`);
  await owner.getByRole("button", { name: "Ask knowledge", exact: true }).click();
  const result = await json<{ status: string; sources: Source[] }>(await ask, 200);
  expect(result.status).toBe("answered");
  expect(result.sources).toHaveLength(1);
  expectSource(result.sources[0]);
  await expect(owner.getByRole("region", { name: "Answer", exact: true })).toContainText(answer);
  await expect(owner.getByRole("region", { name: "Answer", exact: true })).toContainText(document.id);
});

function graph(agentic: boolean) {
  const nodes = [
    { id: "start", kind: "start" },
    ...(!agentic ? [{ id: "knowledge", kind: "knowledge", config: {
      knowledge_base_id: evidence.knowledge, query_source: "workflow_input", input_key: "question", top_k: 1,
    } }] : []),
    { id: "agent", kind: "agent", config: {
      runner: "langgraph", instruction: "Answer using retrieved evidence.",
      ...(agentic ? { knowledge_base_id: evidence.knowledge } : {}),
    } },
    ...(!agentic ? [{ id: "approval", kind: "approval", config: { prompt: "Approve connected demo?" } }] : []),
    { id: "end", kind: "end" },
  ];
  const edges = nodes.slice(1).map((target, index) => ({
    id: `${nodes[index]!.id}-${target.id}`, source: nodes[index]!.id, target: target.id,
  }));
  return { nodes, edges, entry_node_id: "start" };
}

async function startWorkflow(agentic: boolean) {
  const definition = graph(agentic);
  expect(await json(await owner.request.post("/api/workflows/validate", { data: definition }), 200))
    .toMatchObject({ is_valid: true });
  const workflow = await json<Workflow>(await owner.request.post(
    `/api/workflows?workspace_id=${evidence.workspace}`,
    { data: { name: agentic ? "Connected knowledge tool" : "Connected explicit approval", definition } },
  ), 201);
  expect(workflow.workspace_id).toBe(evidence.workspace);
  const prefix = `/api/workflows/${workflow.id}`;
  const runs = `${prefix}/runs`;
  const started = await owner.request.post(`${runs}/async`, { data: { input: { question } } });
  const run = await json<Identifier>(started, 202);
  expect(started.headers().location).toBe(`${runs}/${run.id}`);
  return { workflow, run, prefix, runPath: `${runs}/${run.id}` };
}

async function waitRun(path: string, expected: string): Promise<Run> {
  let run: Run | undefined;
  await expect.poll(async () => {
    run = await json<Run>(await owner.request.get(path), 200);
    return run.status;
  }, { timeout: 45_000 }).toBe(expected);
  return run!;
}

async function inspect(page: Page, workflow: Workflow, run: Identifier) {
  await page.goto(`/workflows/${workflow.id}?workspace_id=${evidence.workspace}`);
  await expect(page.getByRole("button", { name: "Run workflow", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: new RegExp(run.id) }).click();
}

test("Connected explicit Workflow approval and resume", async () => {
  const people = await Promise.all([admin, member].map(async (page) =>
    json<Identifier>(await page.request.get("/api/auth/me"), 200),
  ));
  const membership = `/api/workspaces/${evidence.workspace}/members`;
  for (const [index, role] of ["admin", "member"].entries()) {
    await json(await owner.request.post(membership, {
      data: { user_id: people[index]!.id, role },
    }), 201);
  }
  evidence.member = people[1]!.id;

  const { workflow, run, runPath } = await startWorkflow(false);
  evidence.explicit = run.id;
  const paused = await waitRun(runPath, "paused");
  expect(paused.workflow_revision).toBe(workflow.revision);
  expect(paused.definition_snapshot).toEqual(workflow.definition);
  expect(paused.node_outputs.knowledge).toMatchObject({ results: [{ chunk_id: evidence.chunk }] });
  expect(JSON.stringify(paused.node_outputs.agent)).toContain(answer);
  const steps = await json<Step[]>(await owner.request.get(`${runPath}/steps`), 200);
  expect(steps.some((step) => step.node_id === "end")).toBe(false);

  const approvalRoot = `${runPath}/approvals`;
  const approval = await json<Identifier & { status: string; run_id: string }>(
    await admin.request.get(`${approvalRoot}/pending`), 200,
  );
  expect(approval).toMatchObject({ status: "pending", run_id: run.id });
  evidence.approval = approval.id;
  const approve = `${approvalRoot}/${approval.id}/approve/async`;
  expect((await member.request.post(approve, { data: { note: "denied member" } })).status()).toBe(403);
  expect((await json<Run>(await owner.request.get(runPath), 200)).status).toBe("paused");
  await inspect(admin, workflow, run);
  await expect(admin.getByText("Approve connected demo?", { exact: true })).toBeVisible();
  const decision = responseFor(admin, approve);
  admin.once("dialog", (dialog) => void dialog.accept());
  await admin.getByRole("button", { name: "Approve and resume" }).click();
  expect((await decision).status()).toBe(202);
  const finished = await waitRun(runPath, "completed");
  expect(finished.id).toBe(run.id);
  expect(finished.output).toBeTruthy();
  expect((await json<Trace[]>(await owner.request.get(`${runPath}/trace`), 200)).length).toBeGreaterThan(0);
});

test("Connected Agent knowledge tool and membership revocation", async () => {
  const { workflow, run, runPath, prefix } = await startWorkflow(true);
  evidence.tool = run.id;
  expect(workflow.definition).toMatchObject({ nodes: expect.arrayContaining([
    expect.objectContaining({ id: "agent", config: expect.objectContaining({ knowledge_base_id: evidence.knowledge }) }),
  ]) });
  const completed = await waitRun(runPath, "completed");
  expect(completed.node_outputs.agent).toMatchObject({ status: "answered" });
  const agent = completed.node_outputs.agent as { sources: Source[] };
  expectSource(agent.sources[0]);
  expect((await json<Trace[]>(await owner.request.get(`${runPath}/trace`), 200))
    .some((event) => event.kind === "tool_completed")).toBe(true);
  await inspect(owner, workflow, run);
  const panel = owner.getByRole("region", { name: "Knowledge Agent Answer", exact: true });
  await expect(panel).toContainText(answer);
  await expect(panel).toContainText(evidence.document!);

  expect((await member.request.get(prefix)).status()).toBe(200);
  expect((await member.request.get(knowledgePath)).status()).toBe(200);
  expect((await owner.request.delete(`/api/workspaces/${evidence.workspace}/members/${evidence.member}`)).status()).toBe(204);
  expect((await member.request.get(prefix)).status()).toBe(404);
  expect((await member.request.get(knowledgePath)).status()).toBe(404);
  expect((await member.request.post(`${prefix}/runs/async`, { data: { input: { question } } })).status()).toBe(404);
  await writeFile(join(process.env.ATOMIC7_DEMO_DIR!, "evidence.json"), JSON.stringify(evidence), { flag: "wx" });
});
