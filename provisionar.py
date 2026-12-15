"""Cadastra no Zabbix os hosts do inventário (inventario.toml) pela API JSON-RPC.

Idempotente: pode rodar quantas vezes quiser. Host novo é criado; host existente tem
grupo, templates, macros e status atualizados. Só usa a biblioteca padrão do Python.

Uso:
    python provisionar.py                      # usa inventario.toml e localhost:8080
    python provisionar.py --esperar 300        # espera a API subir (útil logo após o compose)
    python provisionar.py --coletar-agora      # pede a primeira coleta sem esperar o intervalo
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

TIPO_INTERFACE = {"agente": 1, "snmp": 2}
PORTA_PADRAO = {"agente": "10050", "snmp": "161"}


class ErroZabbix(RuntimeError):
    pass


class Zabbix:
    # Vincular templates grandes num host novo pode levar dezenas de segundos.
    def __init__(self, url: str, timeout: float = float(os.getenv("ZABBIX_TIMEOUT", "60"))):
        self.url = url
        self.timeout = timeout
        self.token: str | None = None
        self._id = 0

    def chamar(self, metodo: str, params: Any) -> Any:
        self._id += 1
        corpo = json.dumps({"jsonrpc": "2.0", "method": metodo, "params": params, "id": self._id})
        req = urllib.request.Request(
            self.url, data=corpo.encode(), headers={"Content-Type": "application/json-rpc"}
        )
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            resposta = json.load(resp)
        if "error" in resposta:
            erro = resposta["error"]
            raise ErroZabbix(f"{metodo}: {erro.get('message')} {erro.get('data', '')}".strip())
        return resposta["result"]

    def entrar(self, usuario: str, senha: str) -> None:
        self.token = self.chamar("user.login", {"username": usuario, "password": senha})


@dataclass
class Host:
    nome: str
    grupo: str
    tipo: str
    endereco: str
    templates: list[str]
    porta: str | None = None
    ativo: bool = True
    macros: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.tipo not in TIPO_INTERFACE:
            raise ValueError(f"{self.nome}: tipo deve ser 'agente' ou 'snmp', veio {self.tipo!r}")
        if not self.templates:
            raise ValueError(f"{self.nome}: informe ao menos um template")


def carregar_inventario(caminho: str) -> list[Host]:
    with open(caminho, "rb") as f:
        dados = tomllib.load(f)
    hosts = [Host(**h) for h in dados.get("hosts", [])]
    nomes = [h.nome for h in hosts]
    if repetidos := {n for n in nomes if nomes.count(n) > 1}:
        raise ValueError(f"hosts repetidos no inventário: {', '.join(sorted(repetidos))}")
    return hosts


def montar_interface(host: Host) -> dict[str, Any]:
    try:
        ipaddress.ip_address(host.endereco)
        por_ip = {"useip": 1, "ip": host.endereco, "dns": ""}
    except ValueError:
        por_ip = {"useip": 0, "ip": "", "dns": host.endereco}
    interface = {
        "type": TIPO_INTERFACE[host.tipo],
        "main": 1,
        "port": host.porta or PORTA_PADRAO[host.tipo],
        **por_ip,
    }
    if host.tipo == "snmp":
        interface["details"] = {"version": 2, "bulk": 1, "community": "{$SNMP_COMMUNITY}"}
    return interface


def montar_macros(host: Host) -> list[dict[str, str]]:
    macros = dict(host.macros)
    if host.tipo == "snmp":
        macros.setdefault("{$SNMP_COMMUNITY}", os.getenv("SNMP_COMMUNITY", "public"))
    return [{"macro": nome, "value": valor} for nome, valor in sorted(macros.items())]


def garantir_grupo(zbx: Zabbix, nome: str) -> str:
    existentes = zbx.chamar("hostgroup.get", {"filter": {"name": [nome]}, "output": ["groupid"]})
    if existentes:
        return existentes[0]["groupid"]
    return zbx.chamar("hostgroup.create", {"name": nome})["groupids"][0]


def buscar_templates(zbx: Zabbix, nomes: set[str]) -> dict[str, str]:
    achados = zbx.chamar(
        "template.get", {"filter": {"host": sorted(nomes)}, "output": ["templateid", "host"]}
    )
    por_nome = {t["host"]: t["templateid"] for t in achados}
    if faltando := nomes - por_nome.keys():
        dicas = []
        for nome in sorted(faltando):
            parecidos = zbx.chamar(
                "template.get",
                {"search": {"host": nome.split()[0]}, "output": ["host"], "limit": 10},
            )
            sugestao = ", ".join(t["host"] for t in parecidos) or "nenhum parecido"
            dicas.append(f"{nome!r} (parecidos: {sugestao})")
        raise ErroZabbix("templates não encontrados: " + "; ".join(dicas))
    return por_nome


def garantir_host(zbx: Zabbix, host: Host, groupid: str, templates: dict[str, str]) -> str:
    dados = {
        "groups": [{"groupid": groupid}],
        "templates": [{"templateid": templates[t]} for t in host.templates],
        "macros": montar_macros(host),
        "status": 0 if host.ativo else 1,
    }
    existente = zbx.chamar("host.get", {"filter": {"host": [host.nome]}, "output": ["hostid"]})
    if existente:
        zbx.chamar("host.update", {"hostid": existente[0]["hostid"], **dados})
        return "atualizado"
    zbx.chamar("host.create", {"host": host.nome, "interfaces": [montar_interface(host)], **dados})
    return "criado"


def coletar_agora(zbx: Zabbix, nomes: list[str]) -> int:
    """Pede a coleta imediata dos itens e das regras de descoberta dos hosts."""
    hosts = zbx.chamar("host.get", {"filter": {"host": nomes, "status": 0}, "output": ["hostid"]})
    hostids = [h["hostid"] for h in hosts]
    if not hostids:
        return 0
    ids = [
        i["itemid"]
        for metodo in ("discoveryrule.get", "item.get")
        for i in zbx.chamar(
            metodo,
            # Só agente passivo (0) e SNMP (20): itens dependentes não aceitam coleta imediata.
            {"hostids": hostids, "output": ["itemid"], "filter": {"type": [0, 20], "status": 0}},
        )
    ]
    if ids:
        zbx.chamar("task.create", [{"type": 6, "request": {"itemid": i}} for i in ids])
    return len(ids)


def esperar_api(zbx: Zabbix, segundos: int) -> None:
    limite = time.monotonic() + segundos
    while True:
        try:
            versao = zbx.chamar("apiinfo.version", {})
            print(f"API do Zabbix {versao} disponível")
            return
        except (urllib.error.URLError, OSError, ValueError, ErroZabbix) as e:
            if time.monotonic() > limite:
                raise SystemExit(f"API do Zabbix não respondeu em {segundos} s: {e}") from e
            time.sleep(5)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--inventario", default="inventario.toml")
    p.add_argument(
        "--url", default=os.getenv("ZABBIX_URL", "http://localhost:8080/api_jsonrpc.php")
    )
    p.add_argument("--esperar", type=int, default=0, metavar="SEGUNDOS")
    p.add_argument("--coletar-agora", action="store_true")
    args = p.parse_args(argv)

    hosts = carregar_inventario(args.inventario)
    zbx = Zabbix(args.url)
    if args.esperar:
        esperar_api(zbx, args.esperar)
    zbx.entrar(os.getenv("ZABBIX_USER", "Admin"), os.getenv("ZABBIX_PASSWORD", "zabbix"))

    templates = buscar_templates(zbx, {t for h in hosts for t in h.templates})
    for host in hosts:
        resultado = garantir_host(zbx, host, garantir_grupo(zbx, host.grupo), templates)
        print(f"{host.nome}: {resultado}{'' if host.ativo else ' (desativado)'}")

    if args.coletar_agora:
        total = coletar_agora(zbx, [h.nome for h in hosts])
        print(f"coleta imediata pedida para {total} itens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
