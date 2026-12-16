#!/usr/bin/env bash
# Sobe o ambiente já iniciado, provisiona os hosts e confere a coleta e o Grafana.
# Uso: docker compose up -d --build --wait && ./scripts/teste_ponta_a_ponta.sh
set -euo pipefail

ZBX=${ZABBIX_URL:-http://localhost:8080/api_jsonrpc.php}
GRAFANA=${GRAFANA_URL:-http://localhost:3000}

echo "1) provisionando hosts pelo inventário"
# O provisionamento é idempotente: se uma chamada à API travar, rodar de novo é seguro.
for tentativa in 1 2 3; do
  python3 provisionar.py --esperar 300 && break
  [ "$tentativa" = 3 ] && exit 1
  echo "   tentativa $tentativa falhou, repetindo"
done
python3 provisionar.py --coletar-agora   # segunda execução: só atualiza (idempotente)

rpc() {
  curl -sf "$ZBX" -H 'Content-Type: application/json-rpc' ${TOKEN:+-H "Authorization: Bearer $TOKEN"} \
    -d "{\"jsonrpc\":\"2.0\",\"method\":\"$1\",\"params\":$2,\"id\":1}"
}
TOKEN=$(rpc user.login '{"username":"Admin","password":"zabbix"}' | python3 -c "import json,sys;print(json.load(sys.stdin)['result'])")

ultimo_valor() {  # host, chave do item
  rpc item.get "{\"host\":\"$1\",\"filter\":{\"key_\":\"$2\"},\"output\":[\"lastvalue\",\"lastclock\"]}" \
    | python3 -c "import json,sys;r=json.load(sys.stdin)['result'];print(r[0]['lastvalue'] if r and r[0]['lastclock']!='0' else '')"
}

esperar_valor() {  # host, chave, descrição
  for _ in $(seq 60); do
    v=$(ultimo_valor "$1" "$2")
    if [ -n "$v" ]; then echo "   $3: $v"; return 0; fi
    sleep 5
  done
  echo "   ERRO: $3 sem dados após 5 min"; return 1
}

echo "2) aguardando as primeiras coletas"
esperar_valor servidor-linux agent.ping "agente respondendo (agent.ping)"
esperar_valor switch-snmp system.name "nome do equipamento via SNMP"

echo "3) Grafana: plugin, fonte de dados e painel"
for _ in $(seq 30); do curl -sf "$GRAFANA/api/health" >/dev/null && break; sleep 5; done
curl -sf -u admin:admin "$GRAFANA/api/datasources/uid/zabbix/health" | tee /dev/stderr | grep -q '"status":"OK"'
echo
curl -sf -u admin:admin "$GRAFANA/api/dashboards/uid/visao-geral" | grep -q '"title":"Visão geral da rede"'

echo "OK: Zabbix coletando e Grafana conectado"
