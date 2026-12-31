#!/usr/bin/env node
// browserctl — the browser skill's launcher. It puts the pinned Chrome, the tab
// binding and, when asked, a kept login (an IDENTITY) in front of an
// agent-browser command, so the agent never composes those flags and never
// touches the user's everyday browser profile. Zero dependencies: node:* only,
// Node >= 22. agent-browser owns the Chrome process. `browserctl help` lists it all.
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, rmSync, statSync, chmodSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// The oldest agent-browser whose commands and flags this skill was tested with.
const MIN_AGENT_BROWSER = "0.45.1";
const INSTALL = "npm install -g agent-browser && agent-browser install";
const USAGE = `browserctl: drive a real browser

  browserctl [options] <command> [args]   any agent-browser command: open <url>, snapshot -i, click @e3, ...
  browserctl close [options]              close the session's browser
  browserctl check-page <url|file> [--out <dir>]   errors, failed requests, phone width, accessibility, two screenshots
  browserctl guide [topic]                agent-browser's own guide; 'guide topics' lists the topics
  browserctl doctor [--json]              check the installation
  browserctl identities                   list the kept logins
  browserctl attach (--cdp <port|url> | --auto-connect) [options] <command>      drive a browser the user opened
  browserctl export|import --identity <name> (--out|--in) <file>                 save or load a login

Options, before the command:
  --session <name>    one browser per session; the default is named after the working directory
  --identity <name>   use the kept login of that name; without it the browser starts empty and keeps nothing
  --mode hybrid       open a window, so that a person can log in or click along

'browserctl <command> --help' explains one command.
`;
const SUID_SANDBOX = "/opt/google/chrome/chrome-sandbox";
const HOME = homedir();
const ROOT = join(HOME, ".browserctl");
const PROFILES = join(ROOT, "profiles");
const IDENT = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

function die(msg, code = 2) { process.stderr.write(`browserctl: ${msg}\n`); process.exit(code); }

const OWN = new Set(["doctor", "run", "attach", "identities", "export", "import", "close", "guide", "help", "check-page"]);
const TAKES_WORDS = new Set(["run", "attach", "guide"]);
const VALUE_FLAGS = new Set(["identity", "session", "mode", "cdp", "out", "in"]);
const ONLY_AFTER = { json: "doctor", "auto-connect": "attach", cdp: "attach", in: "import" };

function parse(argv) {
  const opts = {}; let cmd = null;
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--") return { opts, cmd: cmd ?? "run", tail: argv.slice(i + 1) };
    if (a === "--help" || a === "-h") return { opts, cmd: "help", tail: [] };
    if (a.startsWith("--")) {
      const k = a.slice(2);
      if (ONLY_AFTER[k] && ONLY_AFTER[k] !== cmd) die(`${a} goes with ${ONLY_AFTER[k]} here; agent-browser's own options go after its command (see browserctl help)`);
      if (k === "json") { opts.json = true; continue; }
      if (k === "auto-connect") { opts.autoConnect = true; continue; }
      if (!VALUE_FLAGS.has(k)) die(`unknown option ${a}${cmd ? "" : "; agent-browser's own options go after its command"} (see browserctl help)`);
      const v = argv[++i];
      if (v === undefined) die(`${a} needs a value`);
      opts[k] = v;
    } else if (!cmd && OWN.has(a)) cmd = a;
    else if (cmd === "check-page" && !opts.page) opts.page = a;
    // Any other word starts an agent-browser command, which takes all that follows.
    else return { opts, cmd: cmd ?? "run", tail: argv.slice(i) };
  }
  return { opts, cmd, tail: [] };
}

function agentBrowserVersion() {
  const r = spawnSync("agent-browser", ["--version"], { encoding: "utf8" });
  if (r.error || r.status !== 0) return null;
  return (r.stdout.trim().split(/\s+/)[1] || "").replace(/^v/, "");
}

function byVersion(a, b) {
  const x = a.split(".").map((n) => parseInt(n, 10) || 0), y = b.split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < 4; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0);
  return 0;
}

function agentBrowserProblem(version) {
  if (!version) return `agent-browser is not on PATH; install it with: ${INSTALL}`;
  if (byVersion(version, MIN_AGENT_BROWSER) < 0) return `agent-browser ${version} is too old; this skill needs ${MIN_AGENT_BROWSER} or newer: ${INSTALL}`;
  return null;
}

function newestManagedChrome() {
  // agent-browser's own download dir, under the home directory:
  // .agent-browser/browsers/chrome-<ver>/
  const dir = join(HOME, ".agent-browser", "browsers");
  if (!existsSync(dir)) return null;
  const vers = readdirSync(dir).filter((d) => d.startsWith("chrome-")).map((d) => d.slice(7))
    .sort((a, b) => byVersion(b, a));
  const rels = process.platform === "darwin"
    ? ["Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
       "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
       "chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"]
    : ["chrome", "chrome-linux64/chrome", "chrome-linux-arm64/chrome"];
  for (const v of vers) for (const rel of rels) { const p = join(dir, `chrome-${v}`, rel); if (existsSync(p)) return p; }
  return null;
}

function resolveChrome() {
  const candidates = [process.env.BROWSERCTL_CHROME, join(ROOT, "chrome", "current"),
    process.env.AGENT_BROWSER_EXECUTABLE_PATH, newestManagedChrome()];
  for (const c of candidates) {
    if (!c) continue;
    try { if (!statSync(c).isFile()) continue; } catch { continue; /* dangling link or absent */ }
    // chrome/current is a symlink the installer repoints at a versioned dir;
    // hand agent-browser the target so the launch names the real binary.
    try { return resolve(dirname(c), readlinkSync(c)); } catch { return c; }
  }
  return null;
}

function display() {
  if (process.platform === "darwin") return "native";
  if (process.env.DISPLAY) return "x11";
  if (process.env.WAYLAND_DISPLAY) return "wayland";
  return "none";
}

// Ubuntu 23.10+ AppArmor blocks the unprivileged user namespaces Chrome for
// Testing sandboxes with, and CfT ships no setuid helper — Chrome dies with "No
// usable sandbox". Borrow a system Chrome's setuid helper rather than run
// --no-sandbox against untrusted pages. Returns the helper path, "" when the
// namespace sandbox works, or null when neither is available.
function chromeSandbox() {
  if (process.env.CHROME_DEVEL_SANDBOX) return process.env.CHROME_DEVEL_SANDBOX;
  let restricted = false;
  try { restricted = readFileSync("/proc/sys/kernel/apparmor_restrict_unprivileged_userns", "utf8").trim() === "1"; } catch { /* not Linux, or no such knob */ }
  if (!restricted) return "";
  try { const s = statSync(SUID_SANDBOX); if (s.uid === 0 && (s.mode & 0o4000)) return SUID_SANDBOX; } catch { /* absent */ }
  return null;
}
const NO_SANDBOX = `no usable Chrome sandbox: AppArmor restricts user namespaces and there is no setuid-root ${SUID_SANDBOX} (install google-chrome, or point CHROME_DEVEL_SANDBOX at a setuid chrome-sandbox)`;
const sandboxEnv = (sandbox) => (sandbox ? { ...process.env, CHROME_DEVEL_SANDBOX: sandbox } : process.env);
const NO_CHROME = "no Chrome for Testing found (looked at $BROWSERCTL_CHROME, .browserctl/chrome/current under the home directory, $AGENT_BROWSER_EXECUTABLE_PATH and agent-browser's own download); install it with: agent-browser install";

// A helper on disk proves nothing under no_new_privs (a systemd unit can
// set it): the kernel ignores the setuid bit and Chrome aborts. So doctor launches
// Chrome once, sandboxed, and reports the failure line instead of guessing.
function sandboxProbe(chrome, sandbox) {
  const dir = mkdtempSync(join(tmpdir(), "browserctl-probe-"));
  try {
    const r = spawnSync(chrome, ["--headless=new", `--user-data-dir=${dir}`, "--dump-dom", "about:blank"],
      { encoding: "utf8", timeout: 30000, env: sandboxEnv(sandbox) });
    if (r.status === 0) return null;
    const why = (r.stderr || "").split("\n").find((l) => /sandbox|namespace/i.test(l))?.trim() ?? `exit ${r.status ?? r.signal}`;
    let nnp = false;
    try { nnp = /^NoNewPrivs:\s*1/m.test(readFileSync("/proc/self/status", "utf8")); } catch { /* not Linux */ }
    return `Chrome cannot start with its sandbox here: ${why}` + (nnp
      ? " — this process runs with no_new_privs (e.g. a hardened systemd service), so a setuid helper cannot work; the host needs an AppArmor profile granting Chrome for Testing user namespaces"
      : "");
  } finally { rmSync(dir, { recursive: true, force: true }); }
}

// What stops a browser from starting here, in words the user can act on.
function setupProblems(ab, chrome) {
  const problems = [agentBrowserProblem(ab)];
  if (!chrome) problems.push(NO_CHROME);
  const sandbox = chromeSandbox();
  if (sandbox === null) problems.push(NO_SANDBOX);
  else if (chrome) problems.push(sandboxProbe(chrome, sandbox));
  return problems.filter(Boolean);
}

function doctor(opts) {
  const ab = agentBrowserVersion(), chrome = resolveChrome();
  const problems = setupProblems(ab, chrome);
  const report = { ok: problems.length === 0, agentBrowser: ab, chrome, node: process.version, display: display(), problems };
  if (opts.json) process.stdout.write(JSON.stringify(report) + "\n");
  else {
    for (const p of problems) process.stdout.write(`problem: ${p}\n`);
    process.stdout.write(`${report.ok ? "ok" : "not ok"}: agent-browser ${ab ?? "-"}, chrome ${chrome ?? "-"}, node ${process.version}, display ${report.display}\n`);
  }
  process.exit(report.ok ? 0 : 2);
}

function identity(opts) {
  const id = opts.identity;
  if (id !== undefined && !IDENT.test(id)) die("--identity must match [A-Za-z0-9][A-Za-z0-9._-]*");
  return id;
}

function profileDir(id) {
  const p = join(PROFILES, id);
  mkdirSync(p, { recursive: true, mode: 0o700 });
  chmodSync(p, 0o700);  // recursive:true ignores mode on an existing dir
  return p;
}

function sessionName(opts, kind) {
  if (opts.session) return opts.session;
  const h = createHash("sha1").update(process.cwd()).digest("hex").slice(0, 8);
  return `${kind.replaceAll(".", "-")}-${h}`;  // an identity may have a dot, a session may not
}

// The tail is appended after the composed flags, so a passthrough copy of any of
// these would win and repoint the launch at the user's everyday browser; --args
// would let an agent launch Chrome with --no-sandbox against untrusted pages, and
// a file named with --config can hold any of them. For the same reason browserctl
// names a config file of its own, an empty one, which replaces the user's.
const RESERVED = ["--profile", "--executable-path", "--session", "--cdp",
  "--auto-connect", "--headed", "--idle-timeout", "--args", "--config"];

const CONFIG = fileURLToPath(new URL("agent-browser.json", import.meta.url));

// agent-browser reads its flags from the environment as well. Take out what is
// reserved, what would silently pick another browser or login, and CI, which
// makes it start Chrome without its sandbox.
const DROPPED = [...RESERVED.map((f) => f.slice(2).toUpperCase().replaceAll("-", "_")),
  "STATE", "RESTORE", "SESSION_NAME", "PROVIDER", "ENGINE", "IDLE_TIMEOUT_MS"].map((n) => `AGENT_BROWSER_${n}`).concat("CI");
const agentBrowserEnv = (env) => Object.fromEntries(Object.entries(env).filter(([k]) => !DROPPED.includes(k)));

function askSession(...args) {
  try { return JSON.parse(spawnSync("agent-browser", [...args, "--json"], { encoding: "utf8" }).stdout).data; } catch { return null; }
}
const sessionInfo = (session) => askSession("--session", session, "session", "info");

// The session whose Chrome has this login open, or null. Chrome's profile lock
// names the Chrome process, whose parent is that session's agent-browser daemon.
function sessionHolding(id) {
  let pid;
  try { pid = readlinkSync(join(PROFILES, id, "SingletonLock")).split("-").pop(); } catch { return null; }
  const daemon = Number(spawnSync("ps", ["-o", "ppid=", "-p", pid], { encoding: "utf8" }).stdout?.trim());
  return (askSession("session", "list")?.sessions ?? []).find((s) => sessionInfo(s)?.pid === daemon) ?? null;
}

// After a failure: say so when the cause is the setup and not the page, which is
// why nobody has to check the setup up front.
function explain(session, id) {
  const version = agentBrowserVersion();
  const holder = id ? sessionHolding(id) : null;
  let problems = [];
  if (agentBrowserProblem(version)) problems = [agentBrowserProblem(version)];
  else if (holder && holder !== session) problems = [`the login "${id}" is open in session "${holder}", and only one browser can have it open: use that session, close it if it is yours, or leave --identity out`];
  else if (!sessionInfo(session)?.runtime?.browserLaunched) problems = setupProblems(version, resolveChrome());
  for (const p of problems) process.stderr.write(`browserctl: ${p}\n`);
}

// Every call that can start or steer a browser: no config file, no flags from the environment.
const agentBrowser = (session, args, env, io) =>
  spawnSync("agent-browser", ["--session", session, "--config", CONFIG, ...args], { ...io, env: agentBrowserEnv(env) });
const toUrl = (page) => (existsSync(page) ? pathToFileURL(resolve(page)).href : page);

// Run an agent-browser command, and end with its exit code.
function drive(session, args, tail, env, onFailure) {
  const taken = tail.map((a) => a.split("=")[0]).find((f) => RESERVED.includes(f));
  if (taken) die(taken === "--session" ? "--session goes before the command: browserctl --session <name> open <url>"
    : `${taken} is reserved by browserctl and cannot be passed on`);
  if (tail[0] === "connect") die("to drive a browser the user opened: browserctl attach --cdp <port|url> <command>");
  if (tail[0] === "open" && tail[1]) tail = tail.with(1, toUrl(tail[1]));
  const r = agentBrowser(session, [...args, ...tail], env, { stdio: "inherit" });
  if (r.status !== 0) onFailure();
  process.exit(r.error ? 2 : r.status ?? 1);
}

// The browser to start: its session, and the flags and environment around the command.
function launch(opts) {
  const id = identity(opts);
  const mode = opts.mode || "auto";
  if (mode !== "auto" && mode !== "hybrid") die("--mode must be auto or hybrid");
  if (mode === "hybrid" && display() === "none") die("--mode hybrid opens a window and this machine has no display (DISPLAY/WAYLAND_DISPLAY unset); use --mode auto, or run on a machine with a GUI");
  const chrome = resolveChrome();
  if (!chrome) die(NO_CHROME);
  const sandbox = chromeSandbox();
  if (sandbox === null) die(NO_SANDBOX);
  const args = [];
  // Without an identity agent-browser makes a profile for this session and drops it.
  if (id) args.push("--profile", profileDir(id));
  args.push("--executable-path", chrome, "--pin-tab");
  // A headed browser is exempt from agent-browser's default idle timeout; a
  // headless one is reaped after 30 min idle so orphaned daemons don't linger.
  if (mode === "hybrid") args.push("--headed"); else args.push("--idle-timeout", "30m");
  return { session: sessionName(opts, id ?? "page"), args, env: sandboxEnv(sandbox), id };
}

function invoke(opts, tail) {
  const { session, args, env, id } = launch(opts);
  drive(session, args, tail, env, () => explain(session, id));
}

// Runs in the page, as a phone shows it: how wide the page is, and what sticks out.
const PHONE_WIDTH = `(() => {
  const over = (e) => e.getBoundingClientRect().right > screen.width + 1;
  const name = (e) => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + [...e.classList].slice(0, 2).map((c) => "." + c).join("");
  const wide = [...document.body.querySelectorAll("*")].filter((e) => over(e) && !over(e.parentElement)).slice(0, 3).map(name);
  return { screen: screen.width, page: document.documentElement.scrollWidth, meta: !!document.querySelector("meta[name=viewport]"), wide };
})()`;
const CUT_AT_THE_EDGE = `document.head.insertAdjacentHTML("beforeend", "<style>html { width: 100vw; overflow: clip; contain: paint }</style>")`;
const SETTLE = ["wait", "1000"];  // for errors and requests that come after the load

// Load a page on a desktop and on a phone, in a browser of its own, and report
// what is wrong with it. Exit 0: nothing found, 1: problems, 2: could not check.
function checkPage(opts) {
  if (!opts.page) die("check-page needs a <url|file>");
  if (opts.session || opts.mode) die("check-page takes no --session or --mode: it starts a browser of its own, without a window, and closes it");
  const { session, args, env, id } = launch({ ...opts, session: `check-${process.pid}` });
  const dir = opts.out ? resolve(opts.out) : mkdtempSync(join(tmpdir(), "browserctl-check-"));
  mkdirSync(dir, { recursive: true });
  const desktop = join(dir, "desktop.png"), phone = join(dir, "phone.png");
  const steps = {
    size: ["set", "viewport", "1280", "800"], open: ["open", toUrl(opts.page)], settle: SETTLE, a11y: ["a11y"], desktop: ["screenshot", "--full", desktop],
    device: ["set", "device", "iPhone 16"], reload: ["reload"], settleAgain: SETTLE, width: ["eval", PHONE_WIDTH],
    // A phone zooms out, and a full picture grows, until all fits. This one shows what is cut off.
    narrow: ["set", "viewport", "393", "852"], cut: ["eval", CUT_AT_THE_EDGE], phone: ["screenshot", "--full", phone],
    errors: ["errors"], console: ["console"], requests: ["network", "requests"],
  };
  const r = agentBrowser(session, [...args, "batch", "--json", "--bail"], env,
    { input: JSON.stringify(Object.values(steps)), encoding: "utf8", maxBuffer: 1 << 28 });
  let answers = [];
  try { answers = JSON.parse(r.stdout); } catch { process.stderr.write(r.stderr ?? ""); }
  const got = Object.fromEntries(Object.keys(steps).map((k, i) => [k, answers[i]]));
  const failed = Object.keys(steps).find((k) => !got[k]?.success);
  if (failed) explain(session, id);  // before the close, which ends what it looks at
  agentBrowser(session, ["close"], env);
  // Only the first line: the ones after it advise to switch the sandbox off.
  if (failed) die(`could not check ${opts.page}: ${(got[failed]?.error ?? "agent-browser gave no answer").split("\n")[0]}`);

  const MOST = 25;
  const found = [];
  // Both loads report the same thing, and a page can say anything: one short line each.
  const add = (kind, text) => { const line = `${kind.padEnd(8)} ${String(text).replace(/\s+/g, " ").slice(0, 300)}`; if (!found.includes(line)) found.push(line); };
  for (const e of got.errors.result.errors) add("error", e.text);
  for (const m of got.console.result.messages) if (m.type === "error") add("console", m.text);
  for (const q of got.requests.result.requests) {
    // Chrome asks for the icon by itself, and a page may cancel its own requests.
    const bad = q.status >= 400 ? q.status : q.error;
    if (bad && !String(bad).includes("ERR_ABORTED") && !q.url.endsWith("/favicon.ico")) add("request", `${bad} ${q.method} ${q.url}`);
  }
  const w = got.width.result.result;
  if (!w.meta) add("phone", "no <meta name=\"viewport\">, so a phone shows the desktop page, shrunk");
  else if (w.page > w.screen) add("phone", `${w.page} px wide on a ${w.screen} px screen; sticking out: ${w.wide.join(", ") || "unknown"}`);
  for (const v of got.a11y.result.violations)
    if (v.impact === "critical" || v.impact === "serious") add("a11y", `${v.help} (${v.id}, ${v.nodeCount}x): ${v.nodes.slice(0, 2).map((n) => n.target).join(", ")}`);
  process.stdout.write(`${found.length ? `${found.length} problem(s)` : "no problems"} on ${got.open.result.url}\n${found.slice(0, MOST).map((l) => `  ${l}\n`).join("")}`
    + (found.length > MOST ? `  and ${found.length - MOST} more\n` : "")
    + `screenshots: ${desktop} ${phone}\n`);
  process.exit(found.length ? 1 : 0);
}

// agent-browser ships guides that match its version. A topic is a chapter of the
// main guide (authentication, snapshot-refs, ...) or a guide of its own (dogfood, ...).
function guide(topic) {
  const ask = (...args) => spawnSync("agent-browser", ["skills", ...args], { encoding: "utf8", maxBuffer: 1 << 24 });
  if (topic === "topics") {
    const guides = ask("list"), core = ask("path", "core");
    if (guides.status !== 0 || core.status !== 0) die(agentBrowserProblem(agentBrowserVersion()) ?? "agent-browser does not list its guides");
    const chapters = readdirSync(join(core.stdout.trim(), "references")).map((f) => f.replace(/\.md$/, "")).sort();
    process.stdout.write(`${guides.stdout}\nchapters of core: ${chapters.join(", ")}\n`);
    return;
  }
  let r = topic ? ask("get", "core", "--ref", topic) : ask("get", "core");
  if (topic && r.status !== 0) r = ask("get", topic);
  if (r.error) die(agentBrowserProblem(null));
  if (r.status !== 0) die(`no guide on "${topic}"; 'browserctl guide topics' lists them`);
  process.stdout.write(`Where this guide says agent-browser, run browserctl, with --session before the command. browserctl sets and refuses: ${RESERVED.filter((f) => f !== "--session").join(" ")}.\n\n${r.stdout}`);
}

// Attach to a browser someone else owns — the user's own Chrome launched with
// --remote-debugging-port, or any externally-owned browser (Electron, remote
// service). Unlike run, it composes no --profile/--executable-path and needs no
// pinned Chrome: the browser is externally owned and keeps its own profile.
// --pin-tab binds the session to its own tab rather than adopting the active one.
function attach(opts, tail) {
  const cdp = opts.cdp;
  const auto = opts.autoConnect;
  if (!cdp && !auto) die("attach needs --cdp <port|url> or --auto-connect");
  if (cdp && auto) die("attach takes --cdp OR --auto-connect, not both");
  drive(sessionName(opts, "attach"), ["--pin-tab", ...(cdp ? ["--cdp", cdp] : ["--auto-connect"])], tail, process.env, () => {
    const p = agentBrowserProblem(agentBrowserVersion());
    if (p) process.stderr.write(`browserctl: ${p}\n`);
  });
}

const { opts, cmd, tail } = parse(process.argv.slice(2));
if (tail.length && !TAKES_WORDS.has(cmd)) die(`${cmd} does not take "${tail[0]}" (see browserctl help)`);
const needsIdentity = () => { if (!opts.identity) die(`${cmd} needs --identity <name>`); };
switch (cmd) {
  case "help": case null: process.stdout.write(USAGE); break;
  case "doctor": doctor(opts); break;
  case "guide": guide(tail[0]); break;
  case "run": if (!tail.length) die("run needs an agent-browser command"); invoke(opts, tail); break;
  case "check-page": checkPage(opts); break;
  case "attach": if (!tail.length) die("attach needs an agent-browser command"); attach(opts, tail); break;
  case "identities": {
    const names = existsSync(PROFILES)
      ? readdirSync(PROFILES).filter((n) => IDENT.test(n) && statSync(join(PROFILES, n)).isDirectory()).sort()
      : [];
    process.stdout.write(names.map((n) => n + "\n").join("")); break;
  }
  case "export": needsIdentity(); if (!opts.out) die("export needs --out <file>"); invoke(opts, ["state", "save", opts.out]); break;
  case "import": needsIdentity(); if (!opts.in) die("import needs --in <file>"); invoke(opts, ["state", "load", opts.in]); break;
  case "close": invoke(opts, ["close"]); break;
}
