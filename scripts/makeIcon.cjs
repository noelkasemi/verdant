// Draws public/logo.svg into build-resources/icon.png (the exe and window icon). Run: npx electron scripts/makeIcon.cjs
// Electron is already here and renders SVG exactly like the app does, so no image library is needed.
const { app, BrowserWindow } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const SIZE = 512;
app.disableHardwareAcceleration();
app.whenReady().then(async () => {
  const svg = fs.readFileSync(path.join(__dirname, "..", "public", "logo.svg"), "utf8");
  const html = `<style>html,body{margin:0;background:transparent;overflow:hidden}svg{display:block;width:${SIZE}px;height:${SIZE}px}</style>${svg}`;
  const win = new BrowserWindow({ width: SIZE, height: SIZE, show: false, transparent: true, frame: false, webPreferences: { offscreen: true } });
  await win.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(html));
  await new Promise((r) => setTimeout(r, 600));
  const img = await win.webContents.capturePage({ x: 0, y: 0, width: SIZE, height: SIZE });
  const out = path.join(__dirname, "..", "build-resources", "icon.png");
  fs.writeFileSync(out, img.toPNG());
  console.log("wrote", out, img.getSize());
  app.quit();
});
