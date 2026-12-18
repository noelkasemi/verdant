// The window around Verdant. It starts the Python server (the frozen verdant-server.exe once installed, or server.py from source),
// points it at the person's own data folder, and shows it in a window. Closing the window stops the server.
const { app, BrowserWindow, Menu, dialog, shell } = require("electron");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const packaged = app.isPackaged;
// Running from source must never share the installed app's data folder.
if (!app.isPackaged) app.setPath("userData", path.join(app.getPath("appData"), "Verdant-dev"));
const root = packaged ? process.resourcesPath : path.join(__dirname, "..");
const TITLE = "Verdant";
const ICON = path.join(root, packaged ? "icon.png" : "build-resources/icon.png");

let server = null;
let quitting = false;
let serverGone = "";

// A fixed port keeps the browser storage (theme, text size) in the same place from one launch to the next; only a busy port falls back to any free one.
function freePort(preferred) {
  const tryPort = (p) =>
    new Promise((resolve) => {
      const s = net.createServer();
      s.once("error", () => resolve(null));
      s.listen(p, "127.0.0.1", () => s.close(() => resolve(p)));
    });
  return tryPort(preferred).then((p) => p ?? tryPort(0));
}

async function waitForServer(port) {
  for (let i = 0; i < 80; i++) {
    if (serverGone) throw new Error(serverGone);
    try {
      if ((await fetch(`http://127.0.0.1:${port}/api/session`)).ok) return;
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("Verdant did not start in time.");
}

async function startServer() {
  const userData = app.getPath("userData");
  const dataDir = path.join(userData, "data");
  fs.mkdirSync(dataDir, { recursive: true });
  const port = await freePort(47830);
  const env = { ...process.env, PORT: String(port), VERDANT_DATA: dataDir, VERDANT_ROOT: root, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" };
  const devPython = path.join(root, "build", ".venv", "Scripts", "python.exe");
  const [cmd, args] = packaged
    ? [path.join(root, "server", "verdant-server.exe"), []]
    : [fs.existsSync(devPython) ? devPython : "python", [path.join(root, "server.py")]];
  // The server's own log goes to a file next to the data, so a failure can be looked at afterwards.
  const log = fs.openSync(path.join(userData, "verdant-server.log"), "w");
  // Its own working folder, so nothing it does lands in the install folder.
  server = spawn(cmd, args, { env, cwd: userData, windowsHide: true, stdio: ["ignore", log, log] });
  server.on("error", (e) => (serverGone = `Could not start the Verdant server: ${e.message}`));
  server.on("exit", (code) => {
    if (quitting) return;
    serverGone = `The Verdant server stopped (code ${code}). Its log is in ${path.join(userData, "verdant-server.log")}`;
    if (win) { dialog.showErrorBox(TITLE, serverGone); app.quit(); }
  });
  await waitForServer(port);
  return port;
}

// Stops the server and anything it started (windows has no signals, so end the whole process tree).
function stopServer() {
  quitting = true;
  if (server && server.pid && server.exitCode === null) {
    try { execFileSync("taskkill", ["/PID", String(server.pid), "/T", "/F"], { stdio: "ignore" }); } catch { /* already gone */ }
  }
}

let win = null;
let splash = null;

// Shown at once while the server starts; closed when the window has painted.
function openSplash() {
  splash = new BrowserWindow({
    width: 520, height: 360, frame: false, transparent: true, resizable: false, maximizable: false, minimizable: false, fullscreenable: false,
    title: TITLE, icon: ICON, webPreferences: { contextIsolation: true, sandbox: true },
  });
  splash.loadFile(path.join(__dirname, "splash.html"));
  splash.on("closed", () => (splash = null));
}
const closeSplash = () => splash && splash.close();

function openWindow(port) {
  const origin = `http://127.0.0.1:${port}`;
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 1000, minHeight: 640, backgroundColor: "#f6f8f4", show: false, title: TITLE, icon: ICON, autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  // Anything that is not Verdant itself (links in messages, the provider's pages) opens in the person's own browser.
  const external = (url) => /^https?:/i.test(url) && shell.openExternal(url);
  const keepInside = (e, url) => {
    if (!url.startsWith(origin)) { e.preventDefault(); external(url); }
  };
  win.webContents.setWindowOpenHandler(({ url }) => (external(url), { action: "deny" }));
  win.webContents.on("will-navigate", keepInside);
  win.webContents.on("will-redirect", keepInside);
  win.on("page-title-updated", (e) => e.preventDefault());
  // Campaigns only send, and scheduled ones only start, while this is running, so closing asks first.
  win.on("close", (e) => {
    if (quitting) return;
    const quit = dialog.showMessageBoxSync(win, {
      type: "question", buttons: ["Keep Verdant open", "Quit Verdant"], defaultId: 0, cancelId: 0, title: TITLE, message: "Quit Verdant?",
      detail: "Campaigns only send, and scheduled campaigns only start, while Verdant is open. Replies and delivery updates stop arriving too.",
    });
    if (quit === 0) e.preventDefault();
  });
  win.on("closed", () => (win = null));
  let shown = false;
  const reveal = () => { if (shown || !win) return; shown = true; win.show(); closeSplash(); };
  win.once("ready-to-show", reveal);
  setTimeout(reveal, 10000);
  win.loadURL(origin);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.on("before-quit", stopServer);
  app.whenReady().then(async () => {
    Menu.setApplicationMenu(Menu.buildFromTemplate([{ role: "editMenu" }, { role: "viewMenu" }, { role: "windowMenu" }]));
    openSplash();
    try {
      // The splash stays up for at least a moment, so a fast start does not flash.
      const [port] = await Promise.all([startServer(), new Promise((r) => setTimeout(r, 1500))]);
      openWindow(port);
    } catch (err) {
      dialog.showErrorBox(TITLE, String(err && err.message ? err.message : err)); // before closing the splash: the last window closing quits the app
      closeSplash();
      app.quit();
    }
  });
  app.on("window-all-closed", () => app.quit());
}
