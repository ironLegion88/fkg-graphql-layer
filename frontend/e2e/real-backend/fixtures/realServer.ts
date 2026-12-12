import { test as base, expect } from '@playwright/test';
import { spawn, execFileSync, type ChildProcess } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const currentDir = path.dirname(fileURLToPath(import.meta.url));
export const repoRoot = path.resolve(currentDir, '../../../..');
const frontendDir = path.resolve(currentDir, '../../..');

export interface RealServerConfig {
  tempPrefix: string;
  profileRelativePath: string;
  prepareBuild: (tmpDir: string) => { manifestPath: string; outputDir: string };
}

function resolvePythonBin(): string {
  if (process.env.PYTHON_BIN) {
    return process.env.PYTHON_BIN;
  }
  const winVenv = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(winVenv)) {
    return winVenv;
  }
  const posixVenv = path.join(repoRoot, '.venv', 'bin', 'python');
  if (fs.existsSync(posixVenv)) {
    return posixVenv;
  }
  return 'python';
}

function getFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      if (!addr || typeof addr === 'string') {
        srv.close(() => reject(new Error('Failed to allocate free localhost port')));
        return;
      }
      const port = addr.port;
      srv.close((err) => {
        if (err) {
          reject(err);
        } else {
          resolve(port);
        }
      });
    });
  });
}

async function waitForHttp(
  url: string,
  proc: ChildProcess,
  logs: string[],
  validateJson?: (body: unknown) => boolean,
  timeoutMs = 30000,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (proc.exitCode !== null) {
      throw new Error(
        `Process exited early with code ${proc.exitCode} while waiting for ${url}:\n${logs.join('')}`,
      );
    }
    try {
      const res = await fetch(url);
      if (res.ok) {
        if (!validateJson) {
          return;
        }
        const json: unknown = await res.json();
        if (validateJson(json)) {
          return;
        }
      }
    } catch {
      // Server not ready yet
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error(`Timed out waiting for ${url}:\n${logs.join('')}`);
}

function killProcessTree(proc: ChildProcess | undefined): void {
  if (!proc || proc.pid === undefined || proc.exitCode !== null) {
    return;
  }
  if (process.platform === 'win32') {
    try {
      execFileSync('taskkill', ['/PID', String(proc.pid), '/T', '/F'], {
        stdio: 'ignore',
      });
    } catch {
      // Process tree already terminated
    }
  } else {
    try {
      proc.kill('SIGKILL');
    } catch {
      // Process already terminated
    }
  }
}

async function removeDirWithRetry(dirPath: string): Promise<void> {
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      fs.rmSync(dirPath, { recursive: true, force: true });
      return;
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 150));
    }
  }
  try {
    fs.rmSync(dirPath, { recursive: true, force: true });
  } catch {
    // Best-effort temp cleanup
  }
}

type WorkerFixtures = {
  realServerUrl: string;
};

export async function startRealServer(
  config: RealServerConfig,
  provide: (url: string) => Promise<void>,
): Promise<void> {
  const pythonBin = resolvePythonBin();
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), config.tempPrefix));
  let apiProc: ChildProcess | undefined;
  let viteProc: ChildProcess | undefined;

  try {
    const { manifestPath, outputDir } = config.prepareBuild(tmpDir);
    const profilePath = path.join(repoRoot, config.profileRelativePath);

    execFileSync(
      pythonBin,
      ['-m', 'ingestion.build_store', '--manifest', manifestPath, '--output', outputDir],
      { cwd: repoRoot, stdio: 'pipe' },
    );

    const currentJsonPath = path.join(outputDir, 'current.json');
    if (!fs.existsSync(currentJsonPath)) {
      throw new Error(`Expected built store current.json at ${currentJsonPath}`);
    }

    const apiPort = await getFreePort();
    const vitePort = await getFreePort();
    const viteOrigin = `http://127.0.0.1:${vitePort}`;

    const apiLogs: string[] = [];
    apiProc = spawn(
      pythonBin,
      ['-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', String(apiPort)],
      {
        cwd: repoRoot,
        env: {
          ...process.env,
          RDF_STORE_PATH: outputDir,
          ONTOLOGY_PROFILE: profilePath,
          GRAPH_BACKEND: 'oxigraph',
          FRONTEND_ORIGINS: `${viteOrigin},http://localhost:${vitePort}`,
        },
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    );
    apiProc.stdout?.on('data', (chunk: Buffer) => apiLogs.push(chunk.toString()));
    apiProc.stderr?.on('data', (chunk: Buffer) => apiLogs.push(chunk.toString()));

    await waitForHttp(
      `http://127.0.0.1:${apiPort}/health/readiness`,
      apiProc,
      apiLogs,
      (body) =>
        typeof body === 'object' &&
        body !== null &&
        (body as Record<string, unknown>).store_open === true,
    );

    const viteBin = path.join(frontendDir, 'node_modules', 'vite', 'bin', 'vite.js');
    const viteLogs: string[] = [];
    viteProc = spawn(
      process.execPath,
      [viteBin, '--host', '127.0.0.1', '--port', String(vitePort), '--strictPort'],
      {
        cwd: frontendDir,
        env: {
          ...process.env,
          VITE_GRAPHQL_URL: `http://127.0.0.1:${apiPort}/graphql`,
        },
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    );
    viteProc.stdout?.on('data', (chunk: Buffer) => viteLogs.push(chunk.toString()));
    viteProc.stderr?.on('data', (chunk: Buffer) => viteLogs.push(chunk.toString()));

    await waitForHttp(`${viteOrigin}/`, viteProc, viteLogs);

    await provide(viteOrigin);
  } finally {
    killProcessTree(viteProc);
    killProcessTree(apiProc);
    await removeDirWithRetry(tmpDir);
  }
}

export function createRealServerTest(config: RealServerConfig) {
  return base.extend<Record<string, never>, WorkerFixtures>({
    realServerUrl: [
      // eslint-disable-next-line no-empty-pattern
      async ({}, provide) => {
        await startRealServer(config, provide);
      },
      { scope: 'worker' },
    ],
    baseURL: async ({ realServerUrl }, provide) => {
      await provide(realServerUrl);
    },
  });
}

export const test = createRealServerTest({
  tempPrefix: 'fkg-pw-wine-',
  profileRelativePath: path.join('config', 'wine-profile.yaml'),
  prepareBuild: (tmpDir) => ({
    manifestPath: path.join(repoRoot, 'config', 'rdf-sources.yaml'),
    outputDir: tmpDir,
  }),
});

export { expect };
