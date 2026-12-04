"""TC1-TC14: turmas pelo curso e pelos semestres, da fatia de 01/12/2026.

A pergunta: "dá para filtrar as turmas por curso e ano?". A pessoa sabe o
curso, a ênfase e o ano; não sabe as siglas. As siglas saem da grade do
currículo, e o currículo sai do texto.

O risco que estes testes travam é ESCOLHER o currículo pela pessoa. "Elétrica
Telecom" casa com seis currículos de três gerações (3031, 3032, 3033). O
desempate é pelo dado — fica quem tem disciplina nos semestres pedidos —, e
quando o dado não decide, a resposta lista os candidatos em vez de chutar.

Fixture: `dwr-grades-eletrica-telecom.json`, os seis envelopes de grade
capturados em 01/12, dado público sem nome de pessoa.
"""
import json

import pytest

from tests.git import esta_ignorado
from tests.jupiter.conftest import FIXTURES, RAIZ, RoteadorDWR
from usp_mcp.jupiter import cliente, curriculo, ferramentas, server
from usp_mcp.jupiter.erros import ErroJupiter

pytestmark = pytest.mark.contrato

GRADES = FIXTURES / "dwr-grades-eletrica-telecom.json"
LISTAS = {
    "N": FIXTURES / "html-jupCursoLista-codcg3-N.html",
    "V": FIXTURES / "html-jupCursoLista-codcg3-V.html",
}
SEM_OFERTA = FIXTURES / "html-turmas-PSI3323-sem-oferecimento.html"
COM_TURMA = FIXTURES / "html-turmas-PTC3313.html"


class Get:
    """As duas listas de curso pelo `tipo=`, e a página de turmas: PTC3405 tem
    turma (a página de PTC3313 faz as vezes), o resto não tem."""

    def __init__(self):
        self.urls = []

    def __call__(self, url, cabecalhos):
        self.urls.append(url)
        if "jupCursoLista" in url:
            return 200, LISTAS[url[-1]].read_bytes()
        if url.endswith("=PTC3405"):
            return 200, COM_TURMA.read_bytes()
        return 200, SEM_OFERTA.read_bytes()


def _montar():
    respostas = json.loads(GRADES.read_text(encoding="utf-8"))["respostas"]
    rot = RoteadorDWR(respostas)
    get = Get()
    return cliente.ClienteJupiter(rot, transporte_get=get), rot, get


@pytest.mark.politica
def test_tc1_fixture_existe_e_esta_no_git():
    assert GRADES.is_file() and GRADES.stat().st_size > 0
    assert not esta_ignorado(GRADES, RAIZ)


# --- resolução do currículo -------------------------------------------------

def test_tc2_o_dado_desempata_eletrica_telecom_no_4o_ano():
    """Seis candidatos; só o 3032/3160 tem disciplina no 7º e no 8º. O 3033
    publica até o 6º, o 3031/160 vem vazio (medido em 01/12)."""
    c, rot, _ = _montar()
    escolhido, das = curriculo.resolver(c, "eletrica telecom", [7, 8])

    assert escolhido.codigo == "3032/3160"
    assert len(das) == 15
    assert [d.semestre for d in das] == sorted(d.semestre for d in das)
    assert {d.semestre for d in das} == {7, 8}
    # O `tipo` ENVIADO é o do link ativo da lista: V para 3032, N para 3033.
    assert "pubGradeCurricular|3032|3160|V" in rot.enviados
    assert "pubGradeCurricular|3033|3160|N" in rot.enviados


def test_tc3_quando_o_dado_nao_decide_lista_os_candidatos():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="Peça de novo com o código") as exc:
        curriculo.resolver(c, "eletrica telecom", [1])
    assert "3033/3160" in str(exc.value) and "3032/3160" in str(exc.value)


def test_tc4_nenhum_com_o_semestre_diz_o_que_cada_um_publica():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="nenhum tem disciplina") as exc:
        curriculo.resolver(c, "eletrica telecom", [11])
    texto = str(exc.value)
    assert "3031/160" in texto and "grade vazia" in texto
    assert "1º, 2º, 3º, 4º, 5º, 6º semestre" in texto


def test_tc5_busca_vaga_nao_le_grade_nenhuma():
    """"Elétrica" casa com 35 currículos. Ler 35 grades para escolher uma
    martelaria a USP (Invariante 5): a resposta pede para refinar."""
    c, rot, _ = _montar()
    with pytest.raises(ErroJupiter, match="vago demais"):
        curriculo.resolver(c, "eletrica", [7])
    assert rot.enviados == []


def test_tc6_codigo_exato_le_uma_grade_so():
    c, rot, _ = _montar()
    escolhido, das = curriculo.resolver(c, "3032/3160", [7])
    assert escolhido.codigo == "3032/3160"
    assert rot.enviados == ["pubGradeCurricular|3032|3160|V"]
    assert all(d.semestre == 7 for d in das)


def test_tc7_nada_casa_e_erro_legivel():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="nenhum currículo de EP casou"):
        curriculo.resolver(c, "astronautica", [7])


# --- a ferramenta -----------------------------------------------------------

def test_tc8_turmas_pelo_curso_traz_semestre_tipo_e_junta_as_sem_turma():
    c, _, get = _montar()
    texto = server.chamar_ferramenta(
        "turmas", {"curso": "elétrica telecom", "semestres": [7, 8]}, cliente=c
    )
    assert texto.startswith("Currículo 3032/3160")
    assert "15 disciplinas na grade" in texto
    # A sigla é a pedida, e o contexto da grade vai junto.
    assert "PTC3405 — Sistemas de Controle (7º sem., obrigatória)" in texto
    linha = next(l for l in texto.splitlines() if l.startswith("Sem turma publicada agora"))
    assert "PTC3452" in linha and "(8º, obrigatória)" in linha
    assert "semestre ideal não é o semestre em que a disciplina é dada" in texto
    # Uma requisição de turma por disciplina da grade, nenhuma a mais.
    assert sum("obterTurma" in u for u in get.urls) == 15


@pytest.mark.parametrize("argumentos, trecho", [
    ({"siglas": ["PTC3313"], "curso": "eletrica telecom", "semestres": [7]}, "não os dois"),
    ({"siglas": ["PTC3313"], "semestres": [7]}, "só valem junto com curso"),
    ({"curso": "eletrica telecom"}, "números de 1 a 12"),
    ({"curso": "eletrica telecom", "semestres": [0]}, "números de 1 a 12"),
    ({"curso": "eletrica telecom", "semestres": ["sete"]}, "números de 1 a 12"),
    ({}, "nenhuma sigla pedida"),
])
def test_tc9_entradas_misturadas_ou_incompletas_sao_recusadas(argumentos, trecho):
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match=trecho):
        server.chamar_ferramenta("turmas", argumentos, cliente=c)


def test_tc10_teto_do_modo_curso_diz_quantas_eram(monkeypatch):
    monkeypatch.setattr(ferramentas, "MAX_SIGLAS_CURRICULO", 5)
    c, _, get = _montar()
    with pytest.raises(ErroJupiter, match="tem 15 disciplinas"):
        ferramentas.turmas(curso="eletrica telecom", semestres=[7, 8], cliente=c)
    assert not any("obterTurma" in u for u in get.urls)


def test_tc11_o_schema_anuncia_as_duas_entradas():
    descritor = {f["name"]: f for f in server.listar_ferramentas()}["turmas"]
    props = descritor["inputSchema"]["properties"]
    assert set(props) == {"siglas", "curso", "semestres", "unidade"}
    assert "required" not in descritor["inputSchema"]
    assert "4º ano" in descritor["description"]


# --- o cliente do processo --------------------------------------------------

def test_tc12_o_cliente_e_um_so_por_processo(monkeypatch):
    """Até 01/12 cada chamada montava um cliente, e o cache dele morria com
    ela: o TTL de uma hora das turmas não valia entre duas perguntas."""
    monkeypatch.setattr(server, "_CLIENTE", None)
    primeiro = server._cliente_do_processo()
    assert server._cliente_do_processo() is primeiro


def test_tc13_duas_perguntas_sem_cliente_injetado_reaproveitam_o_cache(monkeypatch):
    """A regra no caminho de produção (`cliente=None`): a segunda pergunta
    pela mesma sigla não volta à USP."""
    get = Get()
    monkeypatch.setattr(server, "_CLIENTE", cliente.ClienteJupiter(
        lambda *a: (200, ""), transporte_get=get))
    server.chamar_ferramenta("turmas", {"siglas": ["PTC3405"]})
    server.chamar_ferramenta("turmas", {"siglas": ["PTC3405"]})
    assert len(get.urls) == 1


def test_tc14_o_cliente_do_processo_nao_e_montado_com_cliente_injetado(monkeypatch):
    monkeypatch.setattr(server, "_CLIENTE", None)
    c, _, _ = _montar()
    server.chamar_ferramenta("turmas", {"siglas": ["PTC3405"]}, cliente=c)
    assert server._CLIENTE is None
