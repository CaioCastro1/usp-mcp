"""TU1-TU16: `turmas` pelo curso em qualquer unidade da USP (etapa A, 03/12/2026).

Até aqui o atalho "curso + semestres" só entendia a Poli: a lista de cursos lida
tinha o código da unidade fixo em 3. A etapa A deixa a pessoa dizer a unidade
(`unidade="IME"`) e descobrir o universo (`unidade="listar"`), sem mudar o que
já funcionava: sem `unidade`, o caminho é o de antes, e não custa requisição
nenhuma a mais.

O que estes testes travam, na ordem em que cada risco apareceu na medição:

- a lista de ingresso (`N`) do IME tem linhas de DUAS células, e a da Poli tem
  três; o leitor exigia três e devolvia zero cursos, sem erro (TU2);
- o código da unidade entra na URL, então só entra se for uma unidade (TU12);
- a Poli, sem `unidade`, não pergunta a lista de unidades (TU6);
- a grade de um curso do IME põe 42 disciplinas no 7º semestre, quase todas
  optativas, e o teto de 30 tem de dizer isso em vez de calar (TU11).

Fixtures, dado público capturado em 03/12: as duas listas de cursos do IME
(`codcg=45`) e, num JSON, a lista das 47 unidades e a grade do Bacharelado em
Ciência da Computação (45052/0, 222 disciplinas, 1º ao 8º semestre).
"""
import json
import re

import pytest

from tests.git import esta_ignorado
from tests.jupiter.conftest import FIXTURES, RAIZ, RoteadorDWR
from usp_mcp.jupiter import cliente, curriculo, ferramentas, indice, server
from usp_mcp.jupiter.erros import ConsultaNegada, ErroJupiter

pytestmark = pytest.mark.contrato

IME = FIXTURES / "dwr-unidades-ime.json"
GRADES_POLI = FIXTURES / "dwr-grades-eletrica-telecom.json"
LISTAS = {
    ("3", "N"): FIXTURES / "html-jupCursoLista-codcg3-N.html",
    ("3", "V"): FIXTURES / "html-jupCursoLista-codcg3-V.html",
    ("45", "N"): FIXTURES / "html-jupCursoLista-codcg45-N.html",
    ("45", "V"): FIXTURES / "html-jupCursoLista-codcg45-V.html",
}
SEM_OFERTA = FIXTURES / "html-turmas-PSI3323-sem-oferecimento.html"


class Get:
    """As listas de curso pelo `codcg=` e `tipo=` da URL; turma nenhuma."""

    def __init__(self):
        self.urls = []

    def __call__(self, url, cabecalhos):
        self.urls.append(url)
        if "jupCursoLista" in url:
            codcg = re.search(r"codcg=(\d+)", url).group(1)
            tipo = re.search(r"tipo=([A-Z])", url).group(1)
            return 200, LISTAS[(codcg, tipo)].read_bytes()
        return 200, SEM_OFERTA.read_bytes()


def _montar():
    respostas = {}
    for arquivo in (GRADES_POLI, IME):
        respostas.update(json.loads(arquivo.read_text(encoding="utf-8"))["respostas"])
    rot = RoteadorDWR(respostas)
    get = Get()
    return cliente.ClienteJupiter(rot, transporte_get=get), rot, get


def _listas_pedidas(get):
    return [u for u in get.urls if "jupCursoLista" in u]


@pytest.mark.politica
def test_tu1_fixtures_existem_estao_no_git_e_sao_pequenas():
    for arquivo in (IME, *(LISTAS[k] for k in (("45", "N"), ("45", "V")))):
        assert arquivo.is_file() and arquivo.stat().st_size > 0
        assert not esta_ignorado(arquivo, RAIZ)
        # Invariante 8: nada acima de ~200 kB entra na janela de contexto.
        assert arquivo.stat().st_size < 200_000


# --- o leitor da lista ------------------------------------------------------

def test_tu2_a_lista_de_ingresso_do_ime_tem_linhas_de_duas_celulas():
    """Medido em 03/12: na Poli a linha é [código, nome, período]; no IME é
    [nome, período]. Com `< 3` o leitor devolvia ZERO cursos para a unidade, e
    a ferramenta responderia que nenhum currículo casou — um vazio que parece
    resposta (Invariante 6)."""
    linhas = indice.ler_lista(LISTAS[("45", "N")].read_bytes())
    assert len(linhas) == 27
    primeira = linhas[0]
    assert (primeira.codcur, primeira.codhab, primeira.tipo) == ("45052", "0", "N")
    assert primeira.nome == "Bacharelado em Ciência da Computação"
    assert not any(l.modulo for l in linhas)


def test_tu3_a_lista_da_poli_continua_lida_como_antes():
    assert len(indice.ler_lista(LISTAS[("3", "N")].read_bytes())) == 23
    assert any(l.modulo for l in indice.ler_lista(LISTAS[("3", "V")].read_bytes()))


# --- o universo de unidades -------------------------------------------------

def test_tu4_as_unidades_saem_do_colegiado_com_sigla_e_codigo():
    c, _, _ = _montar()
    todas = curriculo.unidades(c)
    assert len(todas) == 47
    por_codigo = {u.codigo: u for u in todas}
    assert por_codigo["3"].sigla == "EP"
    assert por_codigo["45"].sigla == "IME"
    assert por_codigo["45"].nome.startswith("Instituto de Matemática")
    assert "( IME )" not in por_codigo["45"].nome


@pytest.mark.parametrize("texto, codigo", [
    ("IME", "45"), ("ime", "45"), ("45", "45"), ("ICMC", "55"),
    ("politécnica", "3"), ("EP", "3"), ("poli", "3"),
])
def test_tu5_a_unidade_e_achada_por_sigla_codigo_ou_pedaco_do_nome(texto, codigo):
    c, _, _ = _montar()
    assert curriculo.achar_unidade(curriculo.unidades(c), texto).codigo == codigo


def test_tu5b_nome_que_casa_com_mais_de_uma_unidade_lista_as_candidatas():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="mais de uma unidade") as exc:
        curriculo.achar_unidade(curriculo.unidades(c), "matemática")
    assert "IME" in str(exc.value) and "ICMC" in str(exc.value)


def test_tu5c_unidade_que_nao_existe_mostra_o_universo_em_vez_de_calar():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="nenhuma unidade casou") as exc:
        curriculo.achar_unidade(curriculo.unidades(c), "xyzzy")
    texto = str(exc.value)
    assert "IME" in texto and "EP" in texto and 'unidade="listar"' in texto


# --- resolver o currículo na unidade ---------------------------------------

def test_tu6_sem_unidade_e_a_poli_e_nao_pergunta_a_lista_de_unidades():
    """O caminho de antes não pode ficar mais caro: sem `unidade`, nenhuma
    consulta DWR a mais e só as listas da Poli (`codcg=3`)."""
    c, rot, get = _montar()
    escolhido, das = curriculo.resolver(c, "eletrica telecom", [7, 8])
    assert escolhido.codigo == "3032/3160" and len(das) == 15
    assert "pubListarColegiado|XXX|0" not in rot.enviados
    assert _listas_pedidas(get) and all("codcg=3&" in u for u in _listas_pedidas(get))


def test_tu7_com_unidade_a_lista_pedida_e_a_da_unidade():
    c, rot, get = _montar()
    escolhido, das = curriculo.resolver(c, "45052/0", [1], unidade="IME")
    assert escolhido.codigo == "45052/0"
    assert len(das) == 8 and {d.semestre for d in das} == {1}
    assert set(_listas_pedidas(get)) == {
        "https://uspdigital.usp.br/jupiterweb/jupCursoLista?codcg=45&tipo=N",
        "https://uspdigital.usp.br/jupiterweb/jupCursoLista?codcg=45&tipo=V",
    }
    # Uma consulta de unidades e UMA grade: o `tipo` enviado é o do link ativo.
    assert rot.enviados == ["pubListarColegiado|XXX|0", "pubGradeCurricular|45052|0|N"]


def test_tu8_curso_que_nao_casa_na_unidade_diz_a_unidade_e_lista_os_dela():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="nenhum currículo de IME casou") as exc:
        curriculo.resolver(c, "astronautica", [1], unidade="IME")
    texto = str(exc.value)
    assert "Bacharelado em Ciência da Computação" in texto
    assert "Só a Poli" not in texto and "da Poli" not in texto


def test_tu8b_sem_unidade_a_mensagem_de_curso_que_nao_casa_ensina_a_unidade():
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match="nenhum currículo de EP casou") as exc:
        curriculo.resolver(c, "astronautica", [7])
    assert 'unidade="listar"' in str(exc.value)


# --- a ferramenta -----------------------------------------------------------

def test_tu9_listar_devolve_o_universo_sem_ler_lista_de_cursos():
    c, rot, get = _montar()
    texto = server.chamar_ferramenta("turmas", {"unidade": "listar"}, cliente=c)
    assert "47 unidades" in texto
    assert re.search(r"^\s*IME\s+45\s+Instituto de Matemática", texto, re.M)
    assert re.search(r"^\s*EP\s+3\s+Escola Politécnica", texto, re.M)
    assert "unidade=" in texto  # ensina o próximo passo
    assert rot.enviados == ["pubListarColegiado|XXX|0"]
    assert get.urls == []


def test_tu10_turmas_do_ime_pelo_curso_de_ponta_a_ponta():
    c, _, get = _montar()
    texto = server.chamar_ferramenta(
        "turmas", {"curso": "45052/0", "unidade": "IME", "semestres": [1]}, cliente=c
    )
    assert texto.startswith("Currículo 45052/0")
    assert "8 disciplinas na grade" in texto
    assert "MAC0101" in texto
    assert sum("obterTurma" in u for u in get.urls) == 8


def test_tu11_o_teto_do_modo_curso_diz_quantas_eram_numa_grade_de_optativas():
    """Medido em 03/12: o 7º semestre do 45052/0 tem 42 disciplinas, 40 delas
    optativas eletivas. A grade do IME põe a optativa num semestre ideal, e o
    teto de 30 recusa; o erro diz o número e o caminho, e nada é lido antes."""
    c, _, get = _montar()
    with pytest.raises(ErroJupiter, match="tem 42 disciplinas"):
        ferramentas.turmas(curso="45052/0", semestres=[7], unidade="IME", cliente=c)
    assert not any("obterTurma" in u for u in get.urls)


@pytest.mark.parametrize("argumentos, trecho", [
    ({"siglas": ["PTC3313"], "unidade": "IME"}, "só vale junto com curso"),
    ({"unidade": "IME"}, "só vale junto com curso"),
    ({"unidade": "IME", "semestres": [1]}, "só vale junto com curso"),
])
def test_tu11b_unidade_sem_curso_e_recusada_e_ensina_o_listar(argumentos, trecho):
    c, _, _ = _montar()
    with pytest.raises(ErroJupiter, match=trecho) as exc:
        server.chamar_ferramenta("turmas", argumentos, cliente=c)
    assert 'unidade="listar"' in str(exc.value)


# --- o cliente --------------------------------------------------------------

def test_tu12_o_codigo_da_unidade_so_vai_para_a_url_se_for_uma_unidade():
    c, _, get = _montar()
    for ruim in ("abc", "45&tipo=V", "", "4 5", "999"):
        with pytest.raises(ConsultaNegada):
            c.obter_lista_cursos(ruim, "N")
    assert get.urls == []
    assert c.obter_lista_cursos("45", "N") == LISTAS[("45", "N")].read_bytes()
    assert get.urls == ["https://uspdigital.usp.br/jupiterweb/jupCursoLista?codcg=45&tipo=N"]


def test_tu13_o_cache_da_lista_e_por_unidade_e_por_tipo():
    c, _, get = _montar()
    ime = c.obter_lista_cursos("45", "N")
    poli = c.obter_lista_cursos("3", "N")
    assert ime != poli
    assert c.obter_lista_cursos("45", "N") == ime and c.obter_lista_cursos("3", "N") == poli
    assert len(_listas_pedidas(get)) == 2


def test_tu14_a_poli_continua_pedindo_sem_consultar_unidades():
    """`modulos` monta o índice pela lista da Poli e não ganha uma consulta."""
    c, rot, get = _montar()
    assert c.obter_lista_cursos_poli("V") == LISTAS[("3", "V")].read_bytes()
    assert rot.enviados == []
    assert get.urls == ["https://uspdigital.usp.br/jupiterweb/jupCursoLista?codcg=3&tipo=V"]


# --- o schema e a assinatura ------------------------------------------------

def test_tu15_o_schema_anuncia_a_unidade_e_nao_exige_nada():
    descritor = {f["name"]: f for f in server.listar_ferramentas()}["turmas"]
    props = descritor["inputSchema"]["properties"]
    assert set(props) == {"siglas", "curso", "semestres", "unidade"}
    assert "required" not in descritor["inputSchema"]
    assert "unidade" in descritor["description"] and "listar" in descritor["description"]
    # A descrição deixa de limitar o curso à Poli, e o padrão fica dito.
    assert "da Poli, como" not in descritor["description"]
    assert "Poli" in props["unidade"]["description"]


def test_tu16_a_assinatura_do_mcp_tem_os_mesmos_parametros_do_schema():
    import inspect

    declarados = {f["name"]: set(f["inputSchema"]["properties"])
                  for f in server.listar_ferramentas()}["turmas"]
    assert declarados == {"siglas", "curso", "semestres", "unidade"}
    assert "unidade" in inspect.signature(ferramentas.turmas).parameters
