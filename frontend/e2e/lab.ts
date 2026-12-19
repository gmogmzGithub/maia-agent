import { execFileSync, spawn } from "node:child_process";
import { expect } from "@playwright/test";

const psql = ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "maia_e2e", "-d", "maia_e2e"];

export function composeArguments(...command: string[]) {
  const project = process.env.MAIA_E2E_PROJECT ?? "";
  if (!/^maia-browser-test-\d+$/.test(project)) throw new Error("Ejecuta el laboratorio aislado");
  const files = ["-f", "compose.e2e.yaml"];
  if (process.env.MAIA_E2E_VIDEO === "1") files.push("-f", "compose.e2e-video.yaml");
  return ["compose", "--env-file", "/dev/null", ...files, "-p", project, ...command];
}

export function compose(...command: string[]) {
  return execFileSync("docker", composeArguments(...command), {
    cwd: "..", encoding: "utf8", timeout: 15_000, stdio: ["ignore", "pipe", "pipe"],
  }).trim();
}

export function sql(query: string) {
  return compose("exec", "-T", "db", ...psql, "-c", query);
}

export function django(code: string) {
  return compose("exec", "-T", "backend", "python", "manage.py", "shell", "-c", code).split("\n").at(-1)!;
}

export async function withDatabaseLock(statement: string, contend: () => Promise<void>) {
  const args = composeArguments("exec", "-T", "db", ...psql);
  const barrier = spawn("docker", args, { cwd: ".." });
  const exited = new Promise<void>(resolve => barrier.once("close", () => resolve()));
  let output = "";
  barrier.stdout.on("data", chunk => { output += String(chunk); });
  barrier.stderr.on("data", chunk => { output += String(chunk); });
  barrier.stdin.on("error", () => {});
  barrier.stdin.write(`BEGIN;\n${statement};\n\\echo LAB_LOCK_READY\n`);
  try {
    await expect.poll(() => output).toContain("LAB_LOCK_READY");
    await contend();
  } finally {
    barrier.stdin.end("ROLLBACK;\n");
    await exited;
  }
}
