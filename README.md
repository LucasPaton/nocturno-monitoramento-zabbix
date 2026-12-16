# NOCturno

**Monitoramento de rede estilo NOC com Zabbix e Grafana**: a rede vigiada dia e noite.

[![CI](https://github.com/LucasPaton/nocturno-monitoramento-zabbix/actions/workflows/ci.yml/badge.svg)](https://github.com/LucasPaton/nocturno-monitoramento-zabbix/actions/workflows/ci.yml)
![Zabbix](https://img.shields.io/badge/Zabbix-7.0%20LTS-D40000?logo=zabbix&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-11.6-F46800?logo=grafana&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Ambiente de monitoramento no estilo de um NOC, que sobe com um comando:

- **Zabbix 7.0 LTS** coleta servidores pelo agente e equipamentos de rede por **SNMP**;
- os hosts saem de um **inventário versionado** (`inventario.toml`) e são cadastrados
  pela **API do Zabbix**, sem clicar na interface;
- o **Grafana** já sobe com a fonte de dados do Zabbix e um painel de visão geral
  (problemas ativos, CPU, memória, tráfego e carga).

O laboratório traz um servidor Linux (agente 2 do Zabbix) e um equipamento SNMP
(net-snmp). Um roteador **MikroTik** real entra do mesmo jeito: basta o IP e o SNMP
ativado no RouterOS.

![Painel no Grafana](docs/painel-grafana.png)

## Arquitetura

```mermaid
flowchart LR
    subgraph Monitorados
        A["servidor-linux<br/>Zabbix agent 2"]
        S["switch-snmp<br/>net-snmp"]
        M["roteador MikroTik<br/>(opcional, SNMP)"]
    end
    ZS["Zabbix server"] -- "10050/tcp" --> A
    ZS -- "161/udp SNMPv2c" --> S
    ZS -. "161/udp" .-> M
    ZS --> PG[("PostgreSQL")]
    ZW["Zabbix web<br/>+ API JSON-RPC"] --> PG
    INV["inventario.toml"] --> PR["provisionar.py"] -- "host.create / host.update" --> ZW
    G["Grafana<br/>plugin Zabbix"] -- "API" --> ZW
```

| Parte | Arquivo | Papel |
|---|---|---|
| Ambiente | `docker-compose.yml` | Zabbix server, web, PostgreSQL, agente, equipamento SNMP e Grafana |
| Inventário | `inventario.toml` | Lista de hosts: nome, grupo, tipo (agente ou SNMP), endereço e templates |
| Provisionamento | `provisionar.py` | Cadastra e atualiza hosts pela API, de forma idempotente (só biblioteca padrão) |
| Grafana | `grafana/provisioning`, `grafana/dashboards` | Plugin, fonte de dados e painel versionados |
| Teste ponta a ponta | `scripts/teste_ponta_a_ponta.sh` | Provisiona, espera as primeiras coletas e confere o Grafana |

## Como rodar

Requisitos: Docker com Docker Compose e Python 3.12.

```bash
git clone https://github.com/LucasPaton/nocturno-monitoramento-zabbix.git
cd nocturno-monitoramento-zabbix
docker compose up -d --build --wait
python provisionar.py --esperar 300 --coletar-agora
```

| Serviço | Endereço | Acesso do laboratório |
|---|---|---|
| Zabbix | <http://localhost:8080> | `Admin` / `zabbix` |
| Grafana | <http://localhost:3000> | `admin` / `admin` (painéis também visíveis sem login) |

Para conferir tudo de uma vez: `./scripts/teste_ponta_a_ponta.sh`.

> As senhas acima são as padrão do laboratório. Fora dele, copie `.env.example` para `.env`,
> troque todas e desligue o acesso anônimo do Grafana (`GRAFANA_ANONIMO=false`).

## Monitorando um MikroTik

1. No RouterOS, ative o SNMP com acesso só a partir do servidor Zabbix:

   ```routeros
   /snmp community add name=minha-comunidade addresses=IP_DO_ZABBIX/32 read-access=yes
   /snmp set enabled=yes trap-community=minha-comunidade
   ```

2. No `inventario.toml`, troque o IP do host `roteador-mikrotik` e mude `ativo` para `true`.
3. Rode `SNMP_COMMUNITY=minha-comunidade python provisionar.py --coletar-agora`.

O mesmo vale para qualquer equipamento SNMP: muda só o template.

## Decisões

- **Inventário como código.** Os hosts ficam num arquivo revisável no Git, e o script pode
  rodar quantas vezes for preciso: cria o que falta e atualiza o que mudou.
- **Erros claros.** Se um template não existir, o script diz quais templates parecidos
  existem no Zabbix, em vez de falhar com um erro genérico da API.
- **Comunidade SNMP fora do código.** Vem da variável `SNMP_COMMUNITY` e vira a macro
  `{$SNMP_COMMUNITY}` do host.
- **Coleta imediata.** `--coletar-agora` pede a primeira coleta dos itens e das regras de
  descoberta, sem esperar o intervalo dos templates (útil ao cadastrar um host novo).

## Testes

- `pytest`: leitura e validação do inventário, montagem das interfaces (IP ou DNS, agente
  ou SNMP), idempotência (criar e depois só atualizar) e sugestão de templates parecidos,
  com uma API do Zabbix simulada em memória.
- CI no GitHub Actions: lint (ruff), testes e um job que sobe o ambiente completo com
  Docker Compose, provisiona os hosts, espera dados reais do agente e do SNMP, confere a
  conexão do Grafana com o Zabbix e tira a captura do painel.

## Próximos passos

- Alertas do Zabbix no Telegram.
- Mapa da rede no Zabbix gerado a partir do inventário.
