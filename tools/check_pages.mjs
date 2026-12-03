/**
 * Verify the Cloudflare Pages static preview.
 * Usage: node tools/check_pages.mjs [https://project.pages.dev]
 */
const base = (process.argv[2] || "https://nexus-lead-suite.pages.dev").replace(/\/$/, "");
const checks = [];
const add = (name, ok, extra = "") => checks.push({ name, ok, extra });

const get = async (path) => {
  const res = await fetch(base + path, { redirect: "manual" });
  return { res, text: await res.text() };
};

const main = async () => {
  const root = await get("/");
  add("root redirects", root.res.status >= 300 && root.res.status < 400, `status=${root.res.status}`);
  add(
    "root targets /screens/",
    (root.res.headers.get("location") || "").endsWith("/screens/"),
    root.res.headers.get("location") || ""
  );

  const index = await get("/screens/");
  add("screens returns 200", index.res.status === 200, `status=${index.res.status}`);
  add("static banner injected", index.text.includes("nexus-static-demo"));
  add("live claim removed", !index.text.includes("17/17"));
  add("static chip present", index.text.includes("عرض ثابت — بدون API"));

  const badge = await get("/client-sdk/live-badge.js?v=5");
  add("badge shows STATIC", badge.text.includes("STATIC · عرض تجريبي"));

  const legal = await get("/legal/privacy");
  add("legal page returns 200", legal.res.status === 200, `status=${legal.res.status}`);
  add("legal banner injected", legal.text.includes("nexus-static-demo"));

  for (const c of checks) console.log(`${c.ok ? "PASS" : "FAIL"} ${c.name}${c.extra ? " (" + c.extra + ")" : ""}`);
  const failed = checks.filter((c) => !c.ok).length;
  console.log(`\n${checks.length - failed} passed · ${failed} failed`);
  process.exit(failed ? 1 : 0);
};

main().catch((err) => {
  console.error("check failed:", err.message);
  process.exit(1);
});
