// careTrace 껍데기: 백엔드를 띄우고, 창 하나를 열고, 끝낼 때 백엔드를 정리한다.
const { app, BrowserWindow, dialog, ipcMain, session, shell, Menu } = require('electron');
const crypto = require('crypto');
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');

app.setPath('userData', path.join(process.env.CARETRACE_DEMO_HOME || app.getPath('appData'), 'CareTrace Public'));
const IS_WIN = process.platform === 'win32';
const HEALTH_TIMEOUT_MS = 30000;

let backend = null;
let backendExited = false;
let logStream = null;
let origin = '';
let appToken = '';   // 시작할 때마다 새로 만든다. 명령줄이 아닌 환경 변수로만 백엔드에 넘긴다
let quitting = false;
const tail = [];

function pushTail(text) {
  for (const line of String(text).split(/\r?\n/)) if (line.trim()) tail.push(line);
  while (tail.length > 20) tail.shift();
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function startBackend(dataDir, port) {
  const args = ['-m', 'caretrace_app', '--data', dataDir, '--port', String(port), '--exit-on-stdin-close'];
  let cmd, cwd, webDir, env = { ...process.env };
  if (app.isPackaged) {
    const res = process.resourcesPath;
    cmd = path.join(res, 'python', 'python.exe');
    cwd = path.join(res, 'backend');
    webDir = path.join(res, 'web');
    env = { ...env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1' };
  } else {
    cmd = 'uv';
    cwd = path.join(__dirname, 'backend');
    webDir = path.join(__dirname, 'web', 'dist');
    args.unshift('run', 'python');
    env = { ...env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' };
  }
  args.push('--web', webDir);
  env.CARETRACE_APP_TOKEN = appToken;
  logStream.write(`\n--- ${new Date().toISOString()} 백엔드 시작: ${cmd} ${args.join(' ')}\n`);
  // stdin을 파이프로 둔다: 껍데기가 갑자기 죽어 파이프가 닫히면 백엔드도 스스로 끝낸다
  backend = spawn(cmd, args, { cwd, env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  const onData = (buf) => { logStream.write(buf); pushTail(buf.toString('utf8')); };
  backend.stdout.on('data', onData);
  backend.stderr.on('data', onData);
  backend.on('error', (e) => { backendExited = true; onData(`백엔드를 시작하지 못했습니다: ${e.message}\n`); });
  backend.on('exit', (code, sig) => {
    backendExited = true;
    onData(`백엔드 종료 code=${code} signal=${sig}\n`);
    if (!quitting) {
      dialog.showErrorBox('careTrace', `백엔드가 끝났습니다.\n\n${tail.slice(-8).join('\n')}`);
      app.quit();
    }
  });
}

function stopBackend() {
  const p = backend;
  if (!p || backendExited || !p.pid) return;
  if (IS_WIN) {
    spawnSync('taskkill', ['/T', '/F', '/PID', String(p.pid)], { windowsHide: true });
    return;
  }
  // 개발 모드는 uv가 파이썬을 자식으로 띄우므로 자식까지 정리한다
  const kids = spawnSync('pgrep', ['-P', String(p.pid)]).stdout?.toString().split(/\s+/).filter(Boolean) || [];
  try { p.kill('SIGTERM'); } catch (_) {}
  for (const k of kids) { try { process.kill(Number(k), 'SIGTERM'); } catch (_) {} }
  const t = setTimeout(() => {
    try { p.kill('SIGKILL'); } catch (_) {}
    for (const k of kids) { try { process.kill(Number(k), 'SIGKILL'); } catch (_) {} }
  }, 3000);
  p.once('exit', () => clearTimeout(t));
}

function waitHealthy(port) {
  const deadline = Date.now() + HEALTH_TIMEOUT_MS;
  return new Promise((resolve, reject) => {
    const tryOnce = () => {
      if (backendExited) return reject(new Error('백엔드가 먼저 끝났습니다'));
      const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 1500, headers: { Authorization: `Bearer ${appToken}` } }, (res) => {
        res.resume();
        if (res.statusCode === 200) resolve();
        else retry();
      });
      req.on('error', retry);
      req.on('timeout', () => { req.destroy(); });
    };
    const retry = () => {
      if (Date.now() > deadline) return reject(new Error('백엔드가 30초 안에 준비되지 않았습니다'));
      setTimeout(tryOnce, 300);
    };
    tryOnce();
  });
}

// 저장 위치 확인: 저장 창을 띄워 쓰고, 탐색기에서 열 수 있게 경로를 돌려준다
const savedByUs = new Set();
ipcMain.handle('caretrace:save-file', async (e, bytes, name) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const ext = path.extname(String(name)).replace('.', '') || 'hwpx';
  const r = await dialog.showSaveDialog(win, { defaultPath: String(name), filters: [{ name: ext, extensions: [ext] }] });
  if (r.canceled || !r.filePath) return null;
  fs.writeFileSync(r.filePath, Buffer.from(bytes));
  savedByUs.add(r.filePath);
  return r.filePath;
});
ipcMain.handle('caretrace:reveal', (e, p) => {
  if (savedByUs.has(p) && fs.existsSync(p)) shell.showItemInFolder(p);   // 우리가 저장한 파일만 연다
});

function openWindow() {
  const win = new BrowserWindow({
    title: 'careTrace',
    width: 1360,
    height: 880,
    minWidth: 960,
    minHeight: 640,
    autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, preload: path.join(__dirname, 'preload.js') },
  });
  if (IS_WIN) win.removeMenu();
  win.on('page-title-updated', (e) => e.preventDefault());
  const isOurs = (url) => url.startsWith(origin + '/') || url === origin;
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url) && !isOurs(url)) shell.openExternal(url);
    return { action: isOurs(url) ? 'allow' : 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (!isOurs(url)) {
      e.preventDefault();
      if (/^https?:/i.test(url)) shell.openExternal(url);
    }
  });
  // 첫 주소의 token은 백엔드가 쿠키로 바꾸고 token 없는 주소로 되돌려 보낸다
  win.loadURL(`${origin}/?token=${appToken}`);
  return win;
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const w = BrowserWindow.getAllWindows()[0];
    if (w) { if (w.isMinimized()) w.restore(); w.focus(); }
  });

  app.on('before-quit', () => { quitting = true; stopBackend(); });
  app.on('will-quit', () => { quitting = true; stopBackend(); });
  app.on('window-all-closed', () => app.quit());
  for (const sig of ['SIGTERM', 'SIGINT']) process.on(sig, () => app.quit());

  app.whenReady().then(async () => {
    if (IS_WIN) Menu.setApplicationMenu(null);
    const userData = app.getPath('userData');
    const dataDir = path.join(userData, "demo-data");
    const logDir = path.join(userData, 'logs');
    fs.mkdirSync(dataDir, { recursive: true });
    fs.mkdirSync(logDir, { recursive: true });
    logStream = fs.createWriteStream(path.join(logDir, 'backend.log'), { flags: 'a' });

    try {
      const port = await freePort();
      origin = `http://127.0.0.1:${port}`;
      appToken = crypto.randomBytes(32).toString('hex');
      // 마이크(받아쓰기)와 저장 위치를 골라 쓰기(fileSystem)는 우리 주소에서만 허용한다
      const ses = session.defaultSession;
      const fromOurs = (url) => typeof url === 'string' && (url === origin || url.startsWith(origin + '/'));
      ses.setPermissionRequestHandler((wc, permission, cb, details) => {
        cb((permission === 'media' || permission === 'fileSystem') && fromOurs(details.requestingUrl || wc.getURL()));
      });
      ses.setPermissionCheckHandler((wc, permission, requestingOrigin) =>
        (permission === 'media' || permission === 'fileSystem') && fromOurs(requestingOrigin));

      startBackend(dataDir, port);
      console.log(`careTrace backend port=${port} data=${dataDir}`);
      await waitHealthy(port);
      openWindow();
    } catch (e) {
      quitting = true;
      stopBackend();
      dialog.showErrorBox('careTrace를 시작하지 못했습니다',
        `${e.message}\n\n로그: ${path.join(logDir, 'backend.log')}\n\n${tail.slice(-10).join('\n')}`);
      app.quit();
    }
  });
}
