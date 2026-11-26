import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const load = (n) => JSON.parse(fs.readFileSync(path.join(ROOT, "web/data/sim", n + ".json"), "utf8"));
