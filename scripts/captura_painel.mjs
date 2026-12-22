// Tira a captura do painel do Grafana para o README. Uso: node scripts/captura_painel.mjs saida.png
import { chromium } from "playwright";

const url = "http://localhost:3000/d/visao-geral?orgId=1&from=now-15m&to=now&kiosk&_dash.hideTimePicker";
const saida = process.argv[2] ?? "docs/painel-grafana.png";

const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 960 }, locale: "pt-BR" });
pagina.on("console", (m) => m.type() === "error" && console.log("console:", m.text()));
pagina.on("requestfailed", (r) => console.log("falhou:", r.url(), r.failure()?.errorText));

await pagina.goto(url, { waitUntil: "domcontentloaded", timeout: 120_000 });
try {
  await pagina.waitForSelector(".react-grid-layout", { timeout: 120_000 });
} catch (erro) {
  await pagina.screenshot({ path: saida }); // guarda o que apareceu, para diagnóstico
  throw erro;
}
await pagina.waitForTimeout(10_000); // o Grafana mantém conexões abertas, então espera fixa para as consultas voltarem
await pagina.screenshot({ path: saida });
await navegador.close();
console.log("captura salva em", saida);
