// `npm run dist` builds the Windows installer. Python can't be bundled like a script, so the server is frozen into verdant-server.exe
// (PyInstaller, in a build-only virtual environment) and shipped beside the Electron window. Add `--dir` for an unpacked folder only.
import { build, Platform } from "electron-builder";
import { execFileSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";

const dirOnly = process.argv.includes("--dir");
const pkg = JSON.parse(readFileSync("package.json", "utf8"));
const run = (cmd, args) => execFileSync(cmd, args, { stdio: "inherit" });

// 1. The Python server, frozen. tzdata carries the time-zone data Verdant's schedules need.
const py = "build/.venv/Scripts/python.exe";
if (!existsSync(py)) {
  run("py", ["-3", "-m", "venv", "build/.venv"]);
  run(py, ["-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements.txt", "pyinstaller"]);
}
rmSync("build/py", { recursive: true, force: true });
run(py, ["-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "verdant-server", "--distpath", "build/py", "--workpath", "build/pywork", "--specpath", "build",
  "--collect-data", "tzdata", "--python-option", "X utf8", "server.py"]);

// 2. The window code: only this goes into app.asar.
rmSync("build/app", { recursive: true, force: true });
mkdirSync("build/app/electron", { recursive: true });
mkdirSync("build/app/public", { recursive: true });
cpSync("electron/main.cjs", "build/app/electron/main.cjs");
cpSync("electron/splash.html", "build/app/electron/splash.html");
cpSync("public/logo.svg", "build/app/public/logo.svg"); // the splash shows it
writeFileSync("build/app/package.json", JSON.stringify({ name: pkg.name, productName: pkg.productName, version: pkg.version, description: pkg.description, author: pkg.author, main: "electron/main.cjs" }, null, 2));

await build({
  targets: Platform.WINDOWS.createTarget(dirOnly ? "dir" : "nsis"),
  publish: "never",
  config: {
    appId: "com.verdant.workspace",
    productName: pkg.productName,
    electronVersion: JSON.parse(readFileSync("node_modules/electron/package.json", "utf8")).version,
    files: ["**/*", "!**/node_modules/**"],
    directories: { app: "build/app", output: "release", buildResources: "build-resources" },
    extraResources: [
      { from: "build/py/verdant-server", to: "server" },
      { from: "public", to: "public" },
      { from: "build-resources/icon.png", to: "icon.png" },
    ],
    win: { icon: "build-resources/icon.png" },
    // Per-user install: no administrator prompt, and an uninstall leaves the person's data alone.
    nsis: { oneClick: true, perMachine: false, deleteAppDataOnUninstall: false, artifactName: "Verdant-Setup-${version}.${ext}" },
  },
});
