import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { writeFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";

const root = fileURLToPath(new URL("../../", import.meta.url));
const spec = execFileSync(
  root + ".venv/bin/python",
  [
    "-c",
    "import json; from pyquant.app import app; print(json.dumps(app.openapi()))",
  ],
  {
    cwd: root,
    env: { ...process.env, PYTHONPATH: root + "src" },
    encoding: "utf8",
  },
);
const schema = astToString(await openapiTS(JSON.parse(spec)));
writeFileSync(
  new URL("../src/api-schema.ts", import.meta.url),
  "// Generated from the FastAPI OpenAPI document.\n" + schema,
);
