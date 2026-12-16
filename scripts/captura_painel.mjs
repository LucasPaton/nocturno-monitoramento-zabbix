// Tira a captura do painel do Grafana para o README. Uso: node scripts/captura_painel.mjs saida.png
import { chromium } from "playwright";

const url = "http://localhost:3000/d/visao-geral?orgId=1&from=now-30m&to=now&kiosk";
const saida = process.argv[2] ?? "docs/painel-grafana.png";

const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 960 } });
pagina.on("console", (m) => m.type() === "error" && console.log("console:", m.text()));
pagina.on("requestfailed", (r) => console.log("falhou:", r.url(), r.failure()?.errorText));

await pagina.goto(url, { waitUntil: "networkidle", timeout: 120_000 });
await pagina.waitForSelector(".react-grid-layout", { timeout: 120_000 });
await pagina.waitForTimeout(8_000); // tempo para as consultas dos painéis voltarem
await pagina.screenshot({ path: saida });
await navegador.close();
console.log("captura salva em", saida);
