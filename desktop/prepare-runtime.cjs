const { spawnSync } = require("node:child_process");
const path = require("node:path");

const candidates = [
  process.env.PYTHON_BIN,
  process.platform === "win32" ? "python" : "python3",
  "python"
].filter(Boolean);

let lastResult = null;
for (const python of candidates) {
  const result = spawnSync(
    python,
    [path.join(__dirname, "..", "scripts", "prepare_desktop_runtime.py")],
    { stdio: "inherit" }
  );
  lastResult = result;
  if (!result.error && result.status === 0) {
    process.exit(0);
  }
}

if (lastResult && lastResult.error) {
  console.error(lastResult.error.message);
}
console.error("Unable to prepare the desktop Python runtime. Set PYTHON_BIN to a valid Python 3.11+ interpreter.");
process.exit(lastResult?.status || 1);
