import { build } from "esbuild";
import { copyFile, mkdir } from "node:fs/promises";

await mkdir("dist/assets/backend", { recursive: true });
await Promise.all([
  copyFile("package.json", "dist/package.json"),
  copyFile("../icon.png", "dist/assets/icon.png"),
  copyFile("src/bridge.py", "dist/assets/backend/bridge.py"),
  ...["config.py", "main.py", "tasklog.py", "wanxiang.py"].map(
    (name) => copyFile(`../src/${name}`, `dist/assets/backend/${name}`),
  ),
  build({
    entryPoints: ["src/wanxiang.jsx"],
    outfile: "dist/wanxiang.js",
    bundle: true,
    platform: "node",
    format: "cjs",
    external: ["@raycast/api", "react"],
  }),
]);
