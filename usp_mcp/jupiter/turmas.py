"""Recorte da página de turmas (`obterTurma`) do JupiterWeb.

A pergunta que trouxe isto (§9, 30/11/2026), feita na semana em que a matrícula
abriu: "quero as tardes livres, pegando o 4º ano e o que der do módulo". Nenhuma
das outras três ferramentas sabe dia e hora de aula, e não há consulta DWR de
turma (§5.3 do `notas/jupiter-recon.md`) — esta página é a única fonte.

**A forma, medida em 30/11 em seis siglas.** Cada turma são três tabelas em
sequência, sem id nem classe que as distinga:

1. cabeçalho em pares rótulo/valor: código, início, fim, tipo, observações;
2. horário: linhas de quatro células (dia, início, fim, professor). Uma linha com
   as três primeiras vazias é OUTRO professor do mesmo horário (PTC3313), não um
   horário novo. Turma sem professor publicado tem a quarta célula vazia
   (4323201, as práticas de Física);
3. vagas: a linha de categoria tem cinco células (nome, vagas, inscritos,
   pendentes, matriculados); a linha recuada logo abaixo tem seis, a primeira em
   branco, e é a RESERVA daquela categoria para um curso ou unidade
   ("EP - Engenharia Elétrica - EC 3"). É ela que diz se a vaga é para você.

Entre a 2 e a 3 pode vir "Atividades Didáticas" (coordenação, carga), que não
responde nada sobre a grade e fica de fora.

**A âncora é o texto do rótulo, não a posição.** "Código da Turma:" abre turma,
"Horário" abre a tabela de horário, "Vagas" abre a de vagas. Se a USP mexer no
layout, o que quebra é achar o rótulo — e aí o recorte acha zero turma numa
página que diz ter turma, o que `recortar` transforma em erro, não em silêncio.

Recebe BYTES pelo mesmo motivo do `requisitos.py`: ISO-8859-1.
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field

__all__ = ["Horario", "Reserva", "Vaga", "Turma", "Oferta", "recortar", "SemOferecimento"]

_LINHA = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELULA = re.compile(r"<td\b[^>]*>(.*?)(?=<td\b|$)", re.S | re.I)
_TAG = re.compile(r"<[^>]*>")
_DISCIPLINA = re.compile(r"Disciplina:\s*([A-Z0-9]+)\s*-\s*([^<\n]+)")
_DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
_HORA = re.compile(r"^\d{1,2}:\d{2}$")
# "N?o existe oferecimento para a sigla X" — o "ã" já chega trocado por "?" do
# lado da USP (o byte não está no corpo), então a âncora é o resto da frase.
_SEM_OFERTA = re.compile(r"existe oferecimento para a sigla", re.I)


class SemOferecimento(Exception):
    """A página respondeu, e diz que não há turma publicada para a sigla."""


@dataclass(frozen=True)
class Horario:
    dia: str
    inicio: str
    fim: str
    professores: tuple[str, ...]


@dataclass(frozen=True)
class Reserva:
    """A parte de uma categoria reservada a um curso ou unidade."""

    para: str
    vagas: int
    inscritos: int
    matriculados: int


@dataclass
class Vaga:
    categoria: str
    vagas: int
    inscritos: int
    pendentes: int | None
    matriculados: int
    reservas: list[Reserva] = field(default_factory=list)


@dataclass
class Turma:
    codigo: str
    inicio: str = ""
    fim: str = ""
    tipo: str = ""
    observacoes: str = ""
    horarios: list[Horario] = field(default_factory=list)
    vagas: list[Vaga] = field(default_factory=list)


@dataclass
class Oferta:
    sigla: str
    nome: str
    turmas: list[Turma]


def _texto(trecho: str) -> str:
    sem_tag = _TAG.sub(" ", trecho)
    return re.sub(r"\s+", " ", _html.unescape(sem_tag).replace("\xa0", " ")).strip()


def _linhas(html: str) -> list[list[str]]:
    """Cada `<tr>` folha como lista de textos de célula.

    As linhas de fora (que embrulham tabelas) ou não fecham antes da próxima
    abertura ou não têm texto — o filtro de vazio as descarta.
    """
    saida = []
    for linha in _LINHA.finditer(html):
        corpo = linha.group(1)
        if re.search(r"<table\b", corpo, re.I):
            # Linha de fora: o `</tr>` que casou é de uma tabela de dentro.
            corpo = corpo[corpo.lower().rfind("<tr"):] if "<tr" in corpo.lower() else ""
        celulas = [_texto(c) for c in _CELULA.findall(corpo)]
        if any(celulas):
            saida.append(celulas)
    return saida


def _inteiro(valor: str) -> int | None:
    valor = valor.strip()
    return int(valor) if valor.isdigit() else None


def _rotulo(celula: str) -> str:
    return celula.rstrip(":").strip().lower()


def recortar(bruto: bytes) -> Oferta:
    """Da página crua para as turmas.

    Levanta `SemOferecimento` quando a página diz que não há turma; levanta
    `ValueError` quando a página parece ter turma e o recorte não acha
    nenhuma — layout mudou, e "zero turma" seria a mentira mais cara aqui.
    """
    html = bruto.decode("iso-8859-1") if isinstance(bruto, bytes) else bruto

    if _SEM_OFERTA.search(html) and "Lista de Turmas" not in html:
        raise SemOferecimento()

    casou = _DISCIPLINA.search(_html.unescape(html))
    sigla, nome = (casou.group(1), casou.group(2).strip()) if casou else ("", "")

    turmas: list[Turma] = []
    atual: Turma | None = None
    modo = ""  # "cabecalho" | "horario" | "atividades" | "vagas"

    for celulas in _linhas(html):
        primeira = _rotulo(celulas[0]) if celulas else ""

        if primeira == "código da turma" and len(celulas) >= 2:
            atual = Turma(codigo=celulas[1])
            turmas.append(atual)
            modo = "cabecalho"
            continue
        if atual is None:
            continue

        if primeira == "horário":
            modo = "horario"
            continue
        if primeira == "atividades didáticas" or primeira == "prof(a).":
            modo = "atividades"
            continue
        if len(celulas) >= 5 and celulas[1:5] == ["Vagas", "Inscritos", "Pendentes", "Matriculados"]:
            modo = "vagas"
            continue

        if modo == "cabecalho" and len(celulas) >= 2:
            valor = celulas[1]
            if primeira == "início":
                atual.inicio = valor
            elif primeira == "fim":
                atual.fim = valor
            elif primeira == "tipo da turma":
                atual.tipo = valor
            elif primeira == "observações":
                atual.observacoes = valor.rstrip("/").strip()
            continue

        if modo == "horario" and len(celulas) >= 3:
            dia, ini, fim = celulas[0], celulas[1], celulas[2]
            prof = celulas[3] if len(celulas) > 3 else ""
            if not dia and not ini and not fim:
                # Outro professor do horário de cima (PTC3313).
                if atual.horarios and prof:
                    h = atual.horarios[-1]
                    atual.horarios[-1] = Horario(h.dia, h.inicio, h.fim, h.professores + (prof,))
                continue
            if dia.lower() in _DIAS and _HORA.match(ini) and _HORA.match(fim):
                atual.horarios.append(Horario(dia.lower(), ini, fim, (prof,) if prof else ()))
            continue

        if modo == "vagas":
            if len(celulas) >= 6 and not celulas[0] and atual.vagas:
                n = [_inteiro(c) for c in celulas[2:6]]
                atual.vagas[-1].reservas.append(
                    Reserva(para=celulas[1], vagas=n[0] or 0, inscritos=n[1] or 0,
                            matriculados=n[3] or 0)
                )
            elif len(celulas) >= 5 and celulas[0]:
                n = [_inteiro(c) for c in celulas[1:5]]
                # "Alunos Especiais" traz "-" em pendentes: vira None, não zero.
                atual.vagas.append(
                    Vaga(categoria=celulas[0], vagas=n[0] or 0, inscritos=n[1] or 0,
                         pendentes=n[2], matriculados=n[3] or 0)
                )
            continue

    if not turmas:
        raise ValueError(
            "a página de turmas veio com a lista de turmas, mas o recorte não "
            "achou nenhuma: o layout do JupiterWeb provavelmente mudou."
        )
    return Oferta(sigla=sigla, nome=nome, turmas=turmas)
