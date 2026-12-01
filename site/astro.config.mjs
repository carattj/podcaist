import { readFileSync } from "node:fs";
import { defineConfig } from "astro/config";

const cfg = JSON.parse(readFileSync(new URL("./site.config.json", import.meta.url), "utf8"));
const site = new URL(cfg.siteUrl);

export default defineConfig({
  site: site.origin,
  base: site.pathname === "/" ? undefined : site.pathname.replace(/\/$/, ""),
  output: "static",
  trailingSlash: "ignore",
});
