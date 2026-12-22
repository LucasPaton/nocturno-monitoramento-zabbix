from pathlib import Path

import pytest

import provisionar as p

RAIZ = Path(__file__).resolve().parent.parent


class ZabbixFalso:
    """Imita o mínimo da API do Zabbix em memória."""

    def __init__(self, templates=("Linux by Zabbix agent", "Linux by SNMP", "Mikrotik by SNMP")):
        self.templates = {nome: str(i) for i, nome in enumerate(templates, 1)}
        self.grupos: dict[str, str] = {}
        self.hosts: dict[str, dict] = {}
        self.chamadas: list[str] = []

    def chamar(self, metodo, params):
        self.chamadas.append(metodo)
        if metodo == "hostgroup.get":
            nome = params["filter"]["name"][0]
            return [{"groupid": self.grupos[nome]}] if nome in self.grupos else []
        if metodo == "hostgroup.create":
            self.grupos[params["name"]] = str(100 + len(self.grupos))
            return {"groupids": [self.grupos[params["name"]]]}
        if metodo == "template.get" and "filter" in params:
            pedidos = params["filter"]["host"]
            return [{"host": n, "templateid": i} for n, i in self.templates.items() if n in pedidos]
        if metodo == "template.get":
            termo = params["search"]["host"].lower()
            return [{"host": n} for n in self.templates if termo in n.lower()]
        if metodo == "host.get":
            nomes = params["filter"]["host"]
            return [{"hostid": h["hostid"]} for n, h in self.hosts.items() if n in nomes]
        if metodo == "host.create":
            self.hosts[params["host"]] = {**params, "hostid": str(1000 + len(self.hosts))}
            return {"hostids": [self.hosts[params["host"]]["hostid"]]}
        if metodo == "host.update":
            host = next(h for h in self.hosts.values() if h["hostid"] == params["hostid"])
            host.update(params)
            return {"hostids": [params["hostid"]]}
        raise AssertionError(f"método inesperado: {metodo}")


def _host(**extra):
    base = {
        "nome": "rtr",
        "grupo": "Rede",
        "tipo": "snmp",
        "endereco": "192.0.2.1",
        "templates": ["Mikrotik by SNMP"],
    }
    return p.Host(**{**base, **extra})


def test_inventario_do_repositorio_e_valido():
    hosts = p.carregar_inventario(RAIZ / "inventario.toml")
    assert {h.nome for h in hosts} == {
        "servidor-linux",
        "switch-snmp",
        "roteador-mikrotik",
        "Zabbix server",
    }


def test_inventario_rejeita_repetidos(tmp_path):
    bloco = '[[hosts]]\nnome="a"\ngrupo="g"\ntipo="agente"\nendereco="x"\ntemplates=["t"]\n'
    arquivo = tmp_path / "inv.toml"
    arquivo.write_text(bloco * 2)
    with pytest.raises(ValueError, match="repetidos"):
        p.carregar_inventario(arquivo)


def test_tipo_invalido():
    with pytest.raises(ValueError, match="tipo"):
        _host(tipo="ping")


def test_interface_por_ip_e_por_dns():
    snmp = p.montar_interface(_host())
    assert (snmp["type"], snmp["useip"], snmp["ip"], snmp["port"]) == (2, 1, "192.0.2.1", "161")
    assert snmp["details"]["community"] == "{$SNMP_COMMUNITY}"
    agente = p.montar_interface(_host(tipo="agente", endereco="servidor.local"))
    assert (agente["type"], agente["useip"], agente["dns"], agente["port"]) == (
        1,
        0,
        "servidor.local",
        "10050",
    )
    assert "details" not in agente


def test_comunidade_snmp_vem_do_ambiente(monkeypatch):
    monkeypatch.setenv("SNMP_COMMUNITY", "segredo")
    assert p.montar_macros(_host()) == [{"macro": "{$SNMP_COMMUNITY}", "value": "segredo"}]
    assert p.montar_macros(_host(tipo="agente")) == []


def test_cria_e_depois_so_atualiza():
    zbx = ZabbixFalso()
    templates = p.buscar_templates(zbx, {"Mikrotik by SNMP"})
    grupo = p.garantir_grupo(zbx, "Rede")

    assert p.garantir_host(zbx, _host(), grupo, templates) == "criado"
    assert p.garantir_host(zbx, _host(ativo=False), p.garantir_grupo(zbx, "Rede"), templates) == (
        "atualizado"
    )
    assert len(zbx.hosts) == 1 and len(zbx.grupos) == 1
    assert zbx.hosts["rtr"]["status"] == 1
    assert zbx.chamadas.count("hostgroup.create") == 1


def test_template_inexistente_sugere_parecidos():
    zbx = ZabbixFalso(templates=("MikroTik RB4011 by SNMP",))
    with pytest.raises(p.ErroZabbix, match="MikroTik RB4011 by SNMP"):
        p.buscar_templates(zbx, {"Mikrotik by SNMP"})
