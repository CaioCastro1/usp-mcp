"""IN1-IN13: os instaladores por linha de comando, `install.sh` e `install.ps1`.

Os dois fazem, sem assistente, os seis passos que as mensagens do caminho rápido
do README pedem a um: conferir Python e git, clonar, criar o venv, instalar
editável, copiar o `.env`, conferir com `--auto-verificar`, registrar no Claude
Code e, se a pessoa quiser, obter a chave. Rodados de novo, oferecem reparar ou
desinstalar.

O `install.sh` roda aqui de verdade, como processo, com dublês no PATH e um HOME
falso. O que se afirma é o ARGUMENTO ENVIADO a cada dublê (regra 11 do
CLAUDE.md), e não o texto que o instalador imprime:

  IN1   o `bash -n` aceita o arquivo;
  IN2   nada de bash 4, porque o /bin/bash do macOS é o 3.2;
  IN3   instalação nova: o clone vem da URL deste repositório e cai em
        ~/usp-mcp; o venv nasce dentro do clone; o pip instala editável a partir
        dele; os três servidores são conferidos; os três são registrados no
        escopo de usuário, com o caminho completo; o `.env` é cópia do exemplo;
        e nada roda com sudo;
  IN4   reparar: o `.env` que já existe não muda, a chave não aparece em lugar
        nenhum da saída, e o projeto é atualizado em vez de clonado;
  IN5   desinstalar pelo menu: os três registros saem do Claude Code, a pasta
        some, e os arquivos baixados ficam quando a resposta é não;
  IN6   `--desinstalar` respondido com não: nada some e nada é desregistrado;
  IN7   pasta que não é do usp-mcp: o instalador não instala por cima nem apaga,
        pelas duas portas de entrada;
  IN8   sem Claude Code: termina bem e entrega os comandos e o bloco do Claude
        Desktop com os caminhos de verdade;
  IN9   sem Python, num Linux com apt: o comando com sudo é mostrado, e só roda
        depois do sim, com os pacotes certos;
  IN10  o `install.ps1` é só ASCII, porque o PowerShell 5.1 leria acento como
        Windows-1252;
  IN11  onde há `pwsh`, o parser do PowerShell aceita o `install.ps1`;
  IN12  o `install.ps1` diz os mesmos comandos da mensagem "No Windows" do
        README, conferido pelo texto, porque aqui ele não roda;
  IN13  o README ensina as duas linhas, e todo endereço `raw.githubusercontent`
        deste repositório tem o dono e o ramo certos.

O LIMITE, dito com todas as letras: isto prova que o `install.sh` chama o que
deve, na ordem e com o argumento certo, conforme o que existe no PATH. Não
prova que o brew, o apt, o winget ou o `claude` de verdade fazem o que se
espera, nem que o `install.ps1` RODA num Windows: aqui ele é só lido e, com
`pwsh`, analisado. O que foi rodado de verdade, e onde, está no §9 do SPEC1.md.

Nenhum token real entra aqui: a chave de IN4 tem a forma de uma (32 hex) e o
valor é inventado, para que achá-la na saída prove que o instalador a imprimiu.
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
INSTALL_SH = RAIZ / "install.sh"
INSTALL_PS1 = RAIZ / "install.ps1"
README = RAIZ / "README.md"

URL = "https://github.com/CaioCastro1/usp-mcp.git"
SERVIDORES = ("rucard", "jupiter", "moodle")
CHAVE_FALSA = "0123456789abcdef" * 2

LINHA_SH = "curl -fsSL https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.sh | bash"
LINHA_PS1 = "irm https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.ps1 | iex"

BASH = shutil.which("bash")
precisa_de_bash = pytest.mark.skipif(BASH is None, reason="sem bash nesta máquina")

pytestmark = pytest.mark.politica

# O que o `install.sh` e os dublês usam do sistema. Fora disto, o PATH só tem
# os dublês: nem o `python3`, nem o `git`, nem o `claude` desta máquina entram.
UTILITARIOS = ("bash", "grep", "sed", "cp", "rm", "mkdir", "ls", "wc", "tr",
               "dirname", "cat", "chmod")
DUBLES = ("uname", "id", "git", "python3", "claude", "sudo", "apt-get")


# ------------------------------------------------------------------- dublês


class Mundo:
    """Um HOME falso e uma pasta por dublê, cada um registrando o argv em
    `logs/<nome>.log`, uma linha por chamada. Uma pasta por dublê é o que deixa
    cada teste dizer exatamente o que existe no PATH."""

    def __init__(self, raiz: pathlib.Path):
        self.home = raiz / "home"
        self.logs = raiz / "logs"
        self.dubles = raiz / "dubles"
        self.modelos = raiz / "modelos"
        self.minimo = raiz / "bin_minimo"
        for pasta in (self.home, self.logs, self.dubles, self.modelos, self.minimo):
            pasta.mkdir()
        self.destino = self.home / "usp-mcp"

        for nome in UTILITARIOS:
            real = shutil.which(nome)
            assert real, f"sem `{nome}` nesta máquina; o teste precisa dele para montar o PATH"
            (self.minimo / nome).symlink_to(real)

        self._modelo_do_clone()
        self._modelo_do_python_do_venv()

        self.duble("uname", 'case "$1" in -s) echo Linux ;; *) echo 6.0.0-teste ;; esac')
        self.duble("id", "echo 1000")
        self.duble("git", (
            'case "$1" in\n'
            "  --version) echo 'git version 2.47.0' ;;\n"
            f"  clone) cp -R '{self.modelos / 'clone'}' \"$3\" ;;\n"
            "esac"
        ))
        # O python3 do sistema: `-m venv` monta um venv dublado; o resto (as
        # perguntas de versão) vai para o Python que roda esta suíte, que é 3.11+.
        self.duble("python3", (
            'if [ "$1" = -m ] && [ "$2" = venv ]; then\n'
            '  mkdir -p "$3/bin"\n'
            f"  cp '{self.modelos / 'venv-python'}' \"$3/bin/python\"\n"
            '  chmod +x "$3/bin/python"\n'
            "  exit 0\n"
            "fi\n"
            f"exec '{sys.executable}' \"$@\""
        ))
        for nome in ("claude", "sudo", "apt-get"):
            self.duble(nome)

    def duble(self, nome: str, corpo: str = "exit 0") -> None:
        pasta = self.dubles / nome
        pasta.mkdir(exist_ok=True)
        falso = pasta / nome
        falso.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >> '{self.logs / (nome + '.log')}'\n"
            f"{corpo}\n",
            encoding="utf-8",
        )
        falso.chmod(0o755)

    def _modelo_do_clone(self) -> None:
        """O que o `git clone` dublado entrega: o mínimo que o instalador olha."""
        clone = self.modelos / "clone"
        (clone / ".git").mkdir(parents=True)
        (clone / "scripts").mkdir()
        (clone / "pyproject.toml").write_text('[project]\nname = "usp-mcp"\n', encoding="utf-8")
        (clone / ".env.example").write_text("MOODLE_TOKEN=\n", encoding="utf-8")
        token = clone / "scripts" / "token.sh"
        token.write_text(
            f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{self.logs / 'token.log'}'\n",
            encoding="utf-8",
        )
        token.chmod(0o755)

    def _modelo_do_python_do_venv(self) -> None:
        """O `.venv/bin/python`: `-m pip` cria os quatro comandos, e o
        `--auto-verificar` do moodle diz presente/AUSENTE pelo `.env` do clone,
        na mesma forma que o de verdade (contagem, nunca o valor)."""
        modelo = self.modelos / "venv-python"
        modelo.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >> '{self.logs / 'venv-python.log'}'\n"
            'bin="$(dirname "$0")"\n'
            'destino="$(dirname "$(dirname "$bin")")"\n'
            'case "$1" in\n'
            "  -c) exit 0 ;;\n"
            "  -m)\n"
            '    case "$2" in\n'
            "      pip)\n"
            "        for n in rucard jupiter moodle token; do\n"
            "          printf '#!/bin/sh\\n' > \"$bin/usp-mcp-$n\"\n"
            '          chmod +x "$bin/usp-mcp-$n"\n'
            "        done ;;\n"
            "      usp_mcp.moodle.server)\n"
            "        if grep -q '^MOODLE_TOKEN=..*' \"$destino/.env\" 2>/dev/null; then\n"
            "          echo 'MOODLE_TOKEN         : presente, 32 chars'\n"
            "        else\n"
            "          echo 'MOODLE_TOKEN         : AUSENTE'\n"
            "        fi ;;\n"
            "      usp_mcp.*) echo 'schema x assinatura  : OK' ;;\n"
            "    esac ;;\n"
            "esac\n"
            "exit 0\n",
            encoding="utf-8",
        )

    def argv(self, nome: str) -> list[str]:
        log = self.logs / (nome + ".log")
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def ja_instalado(self) -> None:
        shutil.copytree(self.modelos / "clone", self.destino)

    def rodar(self, respostas: str, *args: str, sem: tuple[str, ...] = ()):
        """O instalador como processo, com as respostas pelo stdin.

        `start_new_session` tira o terminal de controle: sem ele, o `/dev/tty`
        que o instalador prefere abriria o teclado de quem roda a suíte, e o
        teste ficaria esperando uma resposta que não vem.
        """
        caminho = [str(self.dubles / n) for n in DUBLES if n not in sem]
        env = {
            "HOME": str(self.home),
            "PATH": os.pathsep.join([*caminho, str(self.minimo)]),
            "TERM": "dumb",
            "LANG": "C.UTF-8",
        }
        return subprocess.run(
            [BASH, str(INSTALL_SH), *args],
            input=respostas,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=self.home,
            timeout=60,
            start_new_session=True,
        )


@pytest.fixture
def mundo(tmp_path):
    return Mundo(tmp_path)


def clonou(mundo: Mundo) -> bool:
    return any(linha.startswith("clone") for linha in mundo.argv("git"))


# ---------------------------------------------------------- IN1-IN2: forma


@precisa_de_bash
def test_in1_o_bash_aceita_a_sintaxe():
    r = subprocess.run([BASH, "-n", str(INSTALL_SH)], capture_output=True, text=True)
    assert r.returncode == 0, f"`bash -n install.sh` reprovou:\n{r.stderr}"


# O que é de bash 4 ou mais novo, e quebra no 3.2 do macOS. Lista e não
# análise: pega o que alguém escreveria por reflexo num Linux, que é onde o CI
# roda e onde nada disso falharia.
BASH_4 = {
    r"\bdeclare\s+-[a-zA-Z]*A": "array associativo (declare -A)",
    r"\blocal\s+-[a-zA-Z]*A": "array associativo (local -A)",
    r"\bmapfile\b|\breadarray\b": "mapfile/readarray",
    r"\$\{[A-Za-z_][A-Za-z0-9_]*(,,?|\^\^?)\}": "troca de caixa (${x,,} ou ${x^^})",
    r"\$\{[A-Za-z_][A-Za-z0-9_]*@[QEPAaUuLK]\}": "transformação ${x@Q}",
    r"\|&": "|& (pipe de stdout e stderr)",
    r"&>>": "&>> (anexar stdout e stderr)",
    r"\bcoproc\b": "coproc",
    r"\[\[\s+-v\b": "[[ -v nome ]]",
    r"\bwait\s+-n\b": "wait -n",
    r"\[-1\]": "índice negativo de array",
}


def test_in2_nada_de_bash_4_porque_o_do_mac_e_o_3_2():
    achados = []
    for numero, linha in enumerate(INSTALL_SH.read_text(encoding="utf-8").splitlines(), 1):
        if linha.lstrip().startswith("#"):
            continue
        for padrao, nome in BASH_4.items():
            if re.search(padrao, linha):
                achados.append(f"linha {numero}: {nome}: {linha.strip()}")
    assert not achados, (
        "o install.sh usa recurso de bash 4, e o /bin/bash do macOS é o 3.2. "
        "No Linux do CI isso passa; no Mac de quem instala, quebra:\n  " + "\n  ".join(achados)
    )


# ------------------------------------------------------ IN3-IN9: o processo


@precisa_de_bash
def test_in3_instalacao_nova_chama_cada_passo_com_o_argumento_certo(mundo):
    r = mundo.rodar("s\nn\n")  # começar? sim; obter a chave agora? não
    assert r.returncode == 0, r.stdout + r.stderr
    d = mundo.destino

    assert f"clone {URL} {d}" in mundo.argv("git"), "o clone não veio deste repositório para ~/usp-mcp"
    assert f"-m venv {d}/.venv" in mundo.argv("python3"), "o venv não nasceu dentro do clone"

    venv = mundo.argv("venv-python")
    assert any(l.startswith("-m pip install") and l.endswith(f" -e {d}") for l in venv), (
        f"o pip não instalou editável a partir do clone; recebeu: {venv}"
    )
    for s in SERVIDORES:
        assert f"-m usp_mcp.{s}.server --auto-verificar" in venv, f"o usp-{s} não foi conferido"

    esperado = []
    for s in SERVIDORES:
        esperado += [
            f"mcp remove usp-{s} --scope user",
            f"mcp add usp-{s} --scope user -- {d}/.venv/bin/usp-mcp-{s}",
        ]
    assert mundo.argv("claude") == esperado

    assert (d / ".env").read_text(encoding="utf-8") == (d / ".env.example").read_text(encoding="utf-8")
    assert mundo.argv("sudo") == [], "com Python e git presentes, nada roda como administrador"
    assert mundo.argv("token") == [], "a pessoa disse não à chave, e o programa da chave rodou"


@precisa_de_bash
def test_in4_reparar_nao_toca_no_env_nem_mostra_a_chave(mundo):
    mundo.ja_instalado()
    env = mundo.destino / ".env"
    env.write_text(f"MOODLE_TOKEN={CHAVE_FALSA}\n", encoding="utf-8")
    antes = env.read_bytes()

    r = mundo.rodar("1\nn\n")  # atualizar e reparar; trocar a chave? não
    assert r.returncode == 0, r.stdout + r.stderr

    assert env.read_bytes() == antes, "o reparo mexeu no .env, que é onde mora a chave"
    assert CHAVE_FALSA not in r.stdout + r.stderr, "a chave apareceu na saída (Invariante 3)"
    assert f"-C {mundo.destino} pull --ff-only" in mundo.argv("git")
    assert not clonou(mundo), "o reparo clonou por cima de uma instalação"
    assert f"-m venv {mundo.destino}/.venv" in mundo.argv("python3"), "o venv que faltava não foi refeito"
    assert mundo.argv("token") == []


@precisa_de_bash
def test_in5_desinstalar_tira_os_registros_e_apaga_so_a_pasta(mundo):
    mundo.ja_instalado()
    baixado = mundo.home / ".cache" / "usp-mcp" / "moodle" / "lista1.pdf"
    baixado.parent.mkdir(parents=True)
    baixado.write_text("x", encoding="utf-8")

    r = mundo.rodar("2\nn\ns\n")  # desinstalar; apagar os baixados? não; confirma? sim
    assert r.returncode == 0, r.stdout + r.stderr

    assert not mundo.destino.exists()
    assert mundo.home.is_dir()
    assert baixado.exists(), "a pessoa disse não, e os arquivos baixados sumiram"
    assert mundo.argv("claude") == [f"mcp remove usp-{s} --scope user" for s in SERVIDORES]


@precisa_de_bash
def test_in6_desinstalar_respondido_com_nao_nao_apaga_nada(mundo):
    mundo.ja_instalado()
    r = mundo.rodar("n\n", "--desinstalar")  # confirma? não
    assert r.returncode == 0, r.stdout + r.stderr
    assert (mundo.destino / "pyproject.toml").exists()
    assert mundo.argv("claude") == []


@precisa_de_bash
@pytest.mark.parametrize(
    ("args", "respostas"),
    [((), "1\ns\n"), (("--desinstalar",), "s\ns\n")],
    ids=["instalar", "desinstalar"],
)
def test_in7_pasta_que_nao_e_do_usp_mcp_fica_intacta(mundo, args, respostas):
    mundo.destino.mkdir()
    alheio = mundo.destino / "tese.tex"
    alheio.write_text("capítulo 1", encoding="utf-8")

    r = mundo.rodar(respostas, *args)

    assert r.returncode != 0, "o instalador aceitou uma pasta que não é dele"
    # O conteúdo inteiro, e não só o arquivo: sem a guarda, o instalador
    # criava um .venv aqui dentro e só depois falhava, por outro motivo, e um
    # teste que olhasse só o código de saída e o arquivo passaria verde.
    assert sorted(p.name for p in mundo.destino.iterdir()) == ["tese.tex"], (
        "o instalador criou coisa dentro de uma pasta que não é dele"
    )
    assert alheio.read_text(encoding="utf-8") == "capítulo 1"
    assert not any(l.startswith("-m venv") for l in mundo.argv("python3"))
    assert mundo.argv("claude") == []
    assert not clonou(mundo)


@precisa_de_bash
def test_in8_sem_claude_code_entrega_os_comandos_com_os_caminhos_de_verdade(mundo):
    r = mundo.rodar("s\nn\n", sem=("claude",))
    assert r.returncode == 0, r.stdout + r.stderr
    d = mundo.destino
    for s in SERVIDORES:
        assert f"claude mcp add usp-{s} --scope user -- {d}/.venv/bin/usp-mcp-{s}" in r.stdout
        assert f'"command": "{d}/.venv/bin/usp-mcp-{s}"' in r.stdout
    assert f"{mundo.home}/.config/Claude/claude_desktop_config.json" in r.stdout


@precisa_de_bash
@pytest.mark.parametrize("roda", [False, True], ids=["recusa", "aceita"])
def test_in9_sem_python_o_sudo_so_roda_depois_do_sim(mundo, roda):
    # começar? sim; rodar o comando agora? (sim) ou (não, e Enter depois de
    # rodar à mão); ainda falta, tentar de novo? não
    respostas = "s\n" + ("s\n" if roda else "n\n\n") + "n\n"
    r = mundo.rodar(respostas, sem=("python3",))

    assert r.returncode == 1, r.stdout + r.stderr
    assert "sudo apt-get install python3 python3-venv" in r.stdout, "o comando não foi mostrado antes"
    assert mundo.argv("sudo") == (["apt-get install python3 python3-venv"] if roda else [])
    assert not clonou(mundo), "sem Python, o instalador seguiu para o clone"


# ---------------------------------------------- IN10-IN13: o que só se lê


def test_in10_o_install_ps1_e_so_ascii():
    fora = [
        numero
        for numero, linha in enumerate(INSTALL_PS1.read_bytes().splitlines(), 1)
        if any(byte > 0x7F for byte in linha)
    ]
    assert not fora, (
        f"o install.ps1 tem caractere fora do ASCII nas linhas {fora}. O Windows "
        "PowerShell 5.1 lê .ps1 sem BOM como Windows-1252, e o acento vira lixo "
        "na tela de quem rodou o arquivo baixado."
    )


def test_in11_o_powershell_aceita_a_sintaxe_do_install_ps1():
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("sem pwsh nesta máquina; o runner Linux do GitHub tem")
    analise = (
        "$erros = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile("
        f"'{INSTALL_PS1}', [ref]$null, [ref]$erros); "
        "if ($erros.Count) { $erros | ForEach-Object { $_.ToString() }; exit 1 }"
    )
    r = subprocess.run(
        [pwsh, "-NoProfile", "-NonInteractive", "-Command", analise],
        capture_output=True, text=True, timeout=120,
    )
    assert r.returncode == 0, f"o parser do PowerShell recusou o install.ps1:\n{r.stdout}{r.stderr}"


# Os comandos da mensagem "No Windows" do README que o install.ps1 repete. Os
# dois lados são conferidos: mudar o pacote num lugar só reprova aqui.
COMANDOS_DO_WINDOWS = (
    "winget install --id Python.Python.3.13 -e --scope user",
    "winget install --id Git.Git -e --scope user",
)


def test_in12_o_install_ps1_diz_os_comandos_da_mensagem_no_windows():
    ps1 = INSTALL_PS1.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")
    for comando in COMANDOS_DO_WINDOWS:
        assert comando in readme, f"o README não diz mais {comando!r}; o install.ps1 precisa acompanhar"
        assert comando in ps1, f"o install.ps1 não diz {comando!r}, que é o que o README manda"

    for trecho in (URL, "--auto-verificar", "--scope user", "usp-mcp-token.exe", ".env.example"):
        assert trecho in ps1, f"o install.ps1 não traz {trecho!r}"
    assert "Join-Path $Venv 'Scripts'" in ps1, "o venv do Windows tem Scripts, e não bin"
    assert "@('rucard', 'jupiter', 'moodle')" in ps1


RAW = re.compile(r"raw\.githubusercontent\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/")


def test_in13_o_readme_ensina_as_duas_linhas_e_os_enderecos_tem_o_dono_certo():
    readme = README.read_text(encoding="utf-8")
    assert LINHA_SH in readme, f"o README não ensina {LINHA_SH!r}"
    assert LINHA_PS1 in readme, f"o README não ensina {LINHA_PS1!r}"

    errados = []
    for arquivo in (INSTALL_SH, INSTALL_PS1, README):
        for dono, repo, ramo in RAW.findall(arquivo.read_text(encoding="utf-8")):
            if repo == "usp-mcp" and (dono, ramo) != ("CaioCastro1", "main"):
                errados.append(f"{arquivo.name}: {dono}/{repo}/{ramo}")
    assert not errados, (
        "endereço do instalador com dono ou ramo errado. Ele não quebra comando "
        "nenhum aqui: só leva quem instala a um arquivo que não existe.\n  "
        + "\n  ".join(errados)
    )
