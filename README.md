<p align="center"><img src="docs/banner.svg" width="100%" alt="NOCturno: rede vigiada dia e noite com Zabbix e Grafana"></p>

<p align="center">
  <a href="https://github.com/LucasPaton/nocturno-monitoramento-zabbix/actions/workflows/ci.yml"><img src="https://github.com/LucasPaton/nocturno-monitoramento-zabbix/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Zabbix%207.0%20LTS-0B1220?style=flat-square&logo=zabbix&logoColor=38BDF8" alt="Zabbix 7.0 LTS">
  <img src="https://img.shields.io/badge/Grafana%2011.6-0B1220?style=flat-square&logo=grafana&logoColor=38BDF8" alt="Grafana 11.6">
  <img src="https://img.shields.io/badge/PostgreSQL%2016-0B1220?style=flat-square&logo=postgresql&logoColor=38BDF8" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/Docker%20Compose-0B1220?style=flat-square&logo=docker&logoColor=38BDF8" alt="Docker Compose">
</p>

**Um NOC de laboratório que sobe com um comando e já sabe o que vigiar.**
Os hosts saem de um inventário versionado e entram no Zabbix pela API; servidores são coletados pelo agente e
equipamentos de rede por SNMP. O Grafana nasce com a fonte de dados e o painel de visão geral prontos.

**[Arquitetura](#arquitetura) · [Como rodar](#como-rodar) · [Monitorando um MikroTik](#monitorando-um-mikrotik) · [Testes e CI](#testes-e-ci)**

![Painel de visão geral no Grafana: problemas ativos, CPU, memória, tráfego e carga](docs/painel-grafana.png)

## Visão geral

Ambiente de monitoramento no estilo de um NOC:

- **Zabbix 7.0 LTS** coleta servidores pelo agente e equipamentos de rede por **SNMP**;
- os hosts saem de um **inventário versionado** (`inventario.toml`) e são cadastrados
  pela **API do Zabbix**, sem clicar na interface;
- o **Grafana** já sobe com a fonte de dados do Zabbix e um painel de visão geral
  (problemas ativos, CPU, memória, tráfego e carga), com títulos, severidades e legendas em português.

O laboratório traz um servidor Linux (agente 2 do Zabbix) e um equipamento SNMP
(net-snmp). Um roteador **MikroTik** real entra do mesmo jeito: basta o IP e o SNMP
ativado no RouterOS.

## O que o projeto demonstra

- Monitoramento por agente e por SNMPv2c no mesmo servidor Zabbix.
- Inventário como código: cadastro idempotente de hosts pela API JSON-RPC, só com biblioteca padrão.
- Grafana provisionado por arquivo: plugin, fonte de dados e painel versionados no Git.
- Painel pensado para NOC: severidades em português com cores de contraste AA, legendas por host e
  tráfego recebido e enviado diferenciados por traço.
- Teste ponta a ponta no CI com o ambiente inteiro em Docker Compose, coletando dados reais.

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

Para conferir tudo de uma vez: `./scripts/teste_ponta_a_ponta.sh` (no Windows: `.\scripts\teste_ponta_a_ponta.ps1`).

> As senhas acima são as padrão do laboratório. Fora dele, copie `.env.example` para `.env`,
> troque todas e desligue o acesso anônimo do Grafana (`GRAFANA_ANONIMO=false`).

### Monitorando um MikroTik

1. No RouterOS, ative o SNMP com acesso só a partir do servidor Zabbix:

   ```routeros
   /snmp community add name=minha-comunidade addresses=IP_DO_ZABBIX/32 read-access=yes
   /snmp set enabled=yes trap-community=minha-comunidade
   ```

2. No `inventario.toml`, troque o IP do host `roteador-mikrotik` e mude `ativo` para `true`.
3. Rode `SNMP_COMMUNITY=minha-comunidade python provisionar.py --coletar-agora`.

O mesmo vale para qualquer equipamento SNMP: muda só o template.

## Testes e CI

- `pytest`: leitura e validação do inventário, montagem das interfaces (IP ou DNS, agente
  ou SNMP), idempotência (criar e depois só atualizar) e sugestão de templates parecidos,
  com uma API do Zabbix simulada em memória.
- CI no GitHub Actions: lint (ruff), testes e um job que sobe o ambiente completo com
  Docker Compose, provisiona os hosts, espera dados reais do agente e do SNMP, confere a
  conexão do Grafana com o Zabbix e tira a captura do painel.

## Decisões técnicas

- **Inventário como código.** Os hosts ficam num arquivo revisável no Git, e o script pode
  rodar quantas vezes for preciso: cria o que falta e atualiza o que mudou.
- **Erros claros.** Se um template não existir, o script diz quais templates parecidos
  existem no Zabbix, em vez de falhar com um erro genérico da API.
- **Comunidade SNMP fora do código.** Vem da variável `SNMP_COMMUNITY` e vira a macro
  `{$SNMP_COMMUNITY}` do host.
- **Coleta imediata.** `--coletar-agora` pede a primeira coleta dos itens e das regras de
  descoberta, sem esperar o intervalo dos templates (útil ao cadastrar um host novo).

## Limitações e próximos passos

- Limitação conhecida: os cabeçalhos da tabela de problemas (Host, Severity, Problem, Age, Time) são fixos em
  inglês no plugin do Zabbix para o Grafana, e os nomes de itens e alertas vêm em inglês dos templates oficiais.
  O painel traduz os títulos, as severidades e as legendas.
- Alertas do Zabbix no Telegram.
- Mapa da rede no Zabbix gerado a partir do inventário.

## Autor

Lucas Paton · [LinkedIn](https://www.linkedin.com/in/lucas-paton-120620268) · [GitHub](https://github.com/LucasPaton)
