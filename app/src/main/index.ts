import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron'
import { writeFile } from 'fs/promises'
import { join } from 'path'
import { toIcs } from '../shared/ics'
import type { ApplyResult, ApprovedPlan, PlannedItem } from '../shared/types'
import { createBackend } from './backend'
import { openWithTimeout, resolveSourcePath } from './openFile'

const backend = createBackend()
/** Only files under the most recently scanned folder may be opened. */
let scannedRoot: string | null = null

function createWindow(): void {
  const win = new BrowserWindow({
    width: 1200,
    height: 800,
    title: 'Student Folder Organizer',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })

  // Open external links in the browser, never inside the app.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url)
    return { action: 'deny' }
  })

  if (process.env.ELECTRON_RENDERER_URL) win.loadURL(process.env.ELECTRON_RENDERER_URL)
  else win.loadFile(join(__dirname, '../renderer/index.html'))
}

function registerIpc(): void {
  ipcMain.handle('pick-folder', async () => {
    const res = await dialog.showOpenDialog({ properties: ['openDirectory'] })
    return res.canceled ? null : res.filePaths[0]
  })

  ipcMain.handle('scan', async (_e, folder: string) => {
    const result = await backend.scan(folder)
    scannedRoot = folder
    return result
  })

  // The executor moves files under plan.root, so only accept the folder this window actually scanned.
  ipcMain.handle('apply', (_e, plan: ApprovedPlan): Promise<ApplyResult> | ApplyResult => {
    if (!scannedRoot || plan?.root !== scannedRoot) {
      return { ok: false, moved: 0, message: 'Nothing was changed: the plan is not for the scanned folder. Scan again.' }
    }
    return backend.apply(plan)
  })
  ipcMain.handle('undo', (): Promise<ApplyResult> | ApplyResult => {
    if (!scannedRoot) return { ok: false, moved: 0, message: 'No folder scanned yet, so there is nothing to undo.' }
    return backend.undo(scannedRoot)
  })

  ipcMain.handle('open-file', async (_e, relPath: string) => {
    if (!scannedRoot) return 'No folder scanned yet.'
    const target = resolveSourcePath(scannedRoot, relPath)
    if ('error' in target) return target.error
    // Never block the UI on the desktop opener (it can hang on Linux); give up after a few seconds.
    return openWithTimeout((p) => shell.openPath(p), target.abs)
  })

  ipcMain.handle('export-ics', async (_e, items: PlannedItem[]) => {
    const res = await dialog.showSaveDialog({
      defaultPath: 'study-plan.ics',
      filters: [{ name: 'iCalendar', extensions: ['ics'] }]
    })
    if (res.canceled || !res.filePath) return null
    await writeFile(res.filePath, toIcs(items), 'utf8')
    return res.filePath
  })
}

app.whenReady().then(() => {
  registerIpc()
  createWindow()
  // Start the local model in the background (local modes only) so the first scan doesn't wait for it.
  void backend.warmUp?.()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
