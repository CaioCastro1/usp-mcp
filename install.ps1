# install.ps1 - instalador do usp-mcp para Windows 11.
#
# Uso, no PowerShell:
#   irm https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.ps1 | iex
#
# Ou com o arquivo baixado. O Windows bloqueia .ps1 por padrao, e o Bypass vale
# so para esta execucao:
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -Desinstalar
#
# Rodado de novo com o usp-mcp ja instalado, ele oferece atualizar e reparar, ou
# desinstalar. Mac e Linux tem o seu, ao lado deste: install.sh.
#
# O QUE ELE FAZ: os seis passos da mensagem "No Windows" do README, na mesma
# ordem e com os mesmos comandos:
#   1. Python 3.11+ e git. Se faltar, winget: Python.Python.3.13 e Git.Git, os
#      dois com --scope user.
#   2. git clone em $HOME\usp-mcp, venv, pip install -e, e o .env copiado do
#      .env.example, nunca por cima de um .env que ja existe.
#   3. --auto-verificar nos tres servidores, que e offline e nao usa a chave.
#   4. claude mcp add, no escopo de usuario, com o caminho completo ate
#      .venv\Scripts.
#   5. A chave do e-Disciplinas pelo usp-mcp-token.exe, se a pessoa quiser.
#   6. A conferencia do moodle de novo, e o resumo.
#
# QUATRO ESCOLHAS QUE PARECEM ESTRANHAS E NAO SAO
#   - Este arquivo e so ASCII, sem acento. O Windows PowerShell 5.1, que e o que
#     vem no Windows 11, le um .ps1 sem BOM como Windows-1252, e todo acento
#     viraria lixo na tela de quem rodou o arquivo baixado.
#     tests/test_instalador.py reprova o primeiro acento que entrar.
#   - Nenhum `exit`. Por `irm | iex` o script roda DENTRO da janela da pessoa, e
#     um exit fecharia essa janela. Falha vira excecao, capturada no fim.
#   - Programa nativo nunca tem o stderr redirecionado com 2>&1: no 5.1, isso
#     transforma a primeira linha de progresso do git em erro. Quem decide se
#     deu certo e o codigo de saida ($LASTEXITCODE).
#   - Tudo mora dentro de uma funcao, chamada na ultima linha. Assim um download
#     cortado no meio nao roda pela metade.
#
# Escrito para o Windows PowerShell 5.1 e o PowerShell 7: sem `??`, sem
# operador ternario, sem `&&` entre comandos.

[CmdletBinding()]
param(
    [switch]$Desinstalar,
    [switch]$Ajuda
)

function Invoke-UspMcpInstalador {
    param([bool]$Desinstalar, [bool]$Ajuda)

    $RepoUrl = 'https://github.com/CaioCastro1/usp-mcp.git'
    $UrlInstalador = 'https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.ps1'
    $UrlIssues = 'https://github.com/CaioCastro1/usp-mcp/issues'
    $Servidores = @('rucard', 'jupiter', 'moodle')
    $Marcador = 'usp-mcp-instalador-falhou'

    if ($env:USP_MCP_DIR) { $Destino = $env:USP_MCP_DIR } else { $Destino = Join-Path $HOME 'usp-mcp' }
    $Venv = Join-Path $Destino '.venv'
    $VenvScripts = Join-Path $Venv 'Scripts'
    $VenvPy = Join-Path $VenvScripts 'python.exe'
    $Token = Join-Path $VenvScripts 'usp-mcp-token.exe'
    # Estado que os passos mudam. Hashtable porque funcao aninhada le as
    # variaveis de quem a chamou, mas nao consegue reatribui-las.
    $Estado = @{ Py = $null; Registro = 'nenhum'; Claude = $null }

    # ------------------------------------------------------------ saida

    function Write-Titulo([string]$Texto) { Write-Host ''; Write-Host $Texto -ForegroundColor White }
    function Write-Info([string]$Texto) { Write-Host "  $Texto" }
    function Write-Ok([string]$Texto) {
        Write-Host '  [ok] ' -ForegroundColor Green -NoNewline
        Write-Host $Texto
    }
    function Write-Aviso([string]$Texto) {
        Write-Host '  [!] ' -ForegroundColor Yellow -NoNewline
        Write-Host $Texto
    }
    function Stop-Instalador([string]$Mensagem, [string[]]$Detalhes = @()) {
        Write-Host ''
        Write-Host "  [x] $Mensagem" -ForegroundColor Red
        foreach ($linha in $Detalhes) { Write-Host "      $linha" }
        throw $Marcador
    }

    # -------------------------------------------------------- perguntas

    function Read-SimNao([string]$Pergunta, [bool]$Padrao) {
        if ($Padrao) { $opcoes = '[S/n]' } else { $opcoes = '[s/N]' }
        while ($true) {
            Write-Host ''
            $resposta = Read-Host "  $Pergunta $opcoes"
            if ($null -eq $resposta) { Stop-Instalador 'Nao consegui ler a sua resposta. Parei aqui.' }
            $resposta = $resposta.Trim().ToLower()
            if ($resposta -eq '') { return $Padrao }
            # Pela primeira letra: "nao" com e sem til, "sim", "s", "y".
            if ($resposta.StartsWith('s') -or $resposta.StartsWith('y')) { return $true }
            if ($resposta.StartsWith('n')) { return $false }
            Write-Info 'Responda s (sim) ou n (nao).'
        }
    }

    function Read-Escolha([int]$Maximo) {
        while ($true) {
            Write-Host ''
            $resposta = Read-Host "  Escolha [1-$Maximo]"
            $numero = 0
            if ([int]::TryParse("$resposta".Trim(), [ref]$numero) -and $numero -ge 1 -and $numero -le $Maximo) {
                return $numero
            }
            Write-Info "Digite um numero de 1 a $Maximo."
        }
    }

    function Wait-Enter([string]$Texto) {
        Write-Host ''
        [void](Read-Host "  $Texto")
    }

    # ------------------------------------------------------- o sistema

    # A janela que ja estava aberta nao enxerga o que acabou de ser instalado.
    # Reler o PATH do registro faz o papel de "abrir uma janela nova".
    function Update-Caminho {
        $maquina = [Environment]::GetEnvironmentVariable('Path', 'Machine')
        $usuario = [Environment]::GetEnvironmentVariable('Path', 'User')
        $env:Path = "$maquina;$usuario"
    }

    # O primeiro Python 3.11+, pelo caminho do python.exe de verdade. O `python`
    # que abre a Microsoft Store e um atalho: com argumento, ele sai com erro sem
    # abrir nada, e por isso conta como ausente sem precisar de caso especial.
    function Find-Python {
        $candidatos = @(
            @{ Exe = 'py'; Extra = @('-3') },
            @{ Exe = 'python'; Extra = @() },
            @{ Exe = 'python3'; Extra = @() }
        )
        $codigo = 'import sys; print(sys.executable) if sys.version_info >= (3, 11) else sys.exit(1)'
        foreach ($c in $candidatos) {
            if (-not (Get-Command $c.Exe -CommandType Application -ErrorAction SilentlyContinue)) { continue }
            $extra = $c.Extra
            $saida = & $c.Exe @extra -c $codigo 2>$null
            if ($LASTEXITCODE -eq 0 -and $saida) {
                $caminho = "$(@($saida)[-1])".Trim()
                if ($caminho -and (Test-Path -LiteralPath $caminho)) { return $caminho }
            }
        }
        return $null
    }

    function Test-Git {
        if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) { return $false }
        & git --version *> $null
        return ($LASTEXITCODE -eq 0)
    }

    # claude.exe (instalador nativo) ou claude.cmd (npm) antes de qualquer outro:
    # o claude.ps1 que o npm tambem cria e barrado pela politica de execucao
    # padrao do Windows.
    function Find-Claude {
        foreach ($nome in @('claude.exe', 'claude.cmd', 'claude')) {
            $achado = Get-Command $nome -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($achado) { return $achado.Source }
        }
        return $null
    }

    function Test-Nosso {
        $pyproject = Join-Path $Destino 'pyproject.toml'
        if (-not (Test-Path -LiteralPath $pyproject)) { return $false }
        return [bool](Select-String -LiteralPath $pyproject -Pattern '^name = "usp-mcp"' -Quiet)
    }

    function Test-PastaVazia([string]$Pasta) {
        return (@(Get-ChildItem -LiteralPath $Pasta -Force -ErrorAction SilentlyContinue).Count -eq 0)
    }

    # No Windows, arquivo em uso nao se apaga nem se sobrescreve. Com o Claude
    # aberto, os servidores rodam a partir do .venv, e tanto o pip (que reescreve
    # os .exe) quanto a desinstalacao falhariam no meio do caminho.
    function Assert-NadaRodando([string]$Acao) {
        $prefixo = $Venv.TrimEnd('\') + '\'
        $emUso = @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
                $_.Path -and $_.Path.StartsWith($prefixo, [StringComparison]::OrdinalIgnoreCase)
            })
        if ($emUso.Count -gt 0) {
            Stop-Instalador "O usp-mcp esta rodando agora: o Claude esta aberto e usando os servidores." @(
                "Feche o Claude (o aplicativo e o Claude Code) e rode o instalador de novo para $Acao.",
                'Nada foi mudado.')
        }
    }

    # Forma, nunca valor (Invariante 3): so o "presente/AUSENTE" que o proprio
    # servidor imprime. Roda de $HOME, como o assistente rodaria.
    function Get-AutoVerificacao([string]$Servidor) {
        Push-Location $HOME
        try {
            $saida = & $VenvPy -m "usp_mcp.$Servidor.server" --auto-verificar | Out-String
            $codigo = $LASTEXITCODE
        } finally {
            Pop-Location
        }
        return @{ Codigo = $codigo; Saida = $saida }
    }

    function Test-ChavePresente {
        if (-not (Test-Path -LiteralPath $VenvPy)) { return $false }
        $r = Get-AutoVerificacao 'moodle'
        return ($r.Codigo -eq 0 -and $r.Saida -match 'MOODLE_TOKEN\s*:\s*presente')
    }

    # ---------------------------------------- passo 1: Python e git

    function Install-Requisitos([bool]$FaltaPy, [bool]$FaltaGit) {
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Write-Info 'O winget e o instalador de programas da Microsoft, que vem no Windows 11.'
            if ($FaltaPy) {
                Write-Info 'O comando que instala o Python, so na sua conta e sem perguntar nada, e:'
                Write-Info ''
                Write-Info '    winget install --id Python.Python.3.13 -e --scope user --source winget'
                if (Read-SimNao 'Rodar agora?' $true) {
                    & winget install --id Python.Python.3.13 -e --scope user --source winget
                    if ($LASTEXITCODE -ne 0) { Write-Aviso 'O winget terminou com erro (a mensagem esta acima).' }
                } else {
                    Write-Info 'Tudo bem. Rode o comando em outra janela do PowerShell e volte aqui.'
                    Wait-Enter 'Aperte Enter quando tiver terminado.'
                }
            }
            if ($FaltaGit) {
                Write-Info 'O comando que instala o git e:'
                Write-Info ''
                Write-Info '    winget install --id Git.Git -e --scope user --source winget'
                Write-Info ''
                Write-Info 'Ele abre a janela do Windows que pergunta se voce permite que o programa'
                Write-Info 'faca alteracoes no computador. Responder e com voce; numa conta que nao e'
                Write-Info 'de administrador, ela pede a senha de uma que seja.'
                if (Read-SimNao 'Rodar agora?' $true) {
                    & winget install --id Git.Git -e --scope user --source winget
                    if ($LASTEXITCODE -ne 0) { Write-Aviso 'O winget terminou com erro (a mensagem esta acima).' }
                } else {
                    Write-Info 'Tudo bem. Rode o comando em outra janela do PowerShell e volte aqui.'
                    Wait-Enter 'Aperte Enter quando tiver terminado.'
                }
            }
        } else {
            Write-Aviso 'Este Windows nao tem o winget. A instalacao e pelos sites oficiais, e e sua:'
            if ($FaltaPy) {
                Write-Info '  Python, em python.org. Na primeira tela do instalador, marque a caixa'
                Write-Info '  "Add python.exe to PATH" antes de clicar em instalar.'
                Start-Process 'https://www.python.org/downloads/windows/'
            }
            if ($FaltaGit) {
                Write-Info '  git, em git-scm.com.'
                Start-Process 'https://git-scm.com/download/win'
            }
            Wait-Enter 'Aperte Enter quando as instalacoes tiverem terminado.'
        }
        Update-Caminho
    }

    function Step-Requisitos {
        Write-Titulo 'Passo 1 de 6 - Python e git'
        Write-Info 'O usp-mcp e escrito em Python (precisa do 3.11 ou mais novo), e o git e o'
        Write-Info 'programa que baixa o projeto.'
        $tentativas = 0
        while ($true) {
            $Estado.Py = Find-Python
            $faltaPy = -not $Estado.Py
            $faltaGit = -not (Test-Git)
            if (-not $faltaPy -and -not $faltaGit) {
                $versao = & $Estado.Py -c 'import platform; print(platform.python_version())'
                Write-Ok "Python $versao em $($Estado.Py)"
                Write-Ok "$(& git --version)"
                return
            }
            if ($faltaPy) { Write-Aviso 'Falta o Python 3.11 ou mais novo. Um python que abre a Microsoft Store conta como ausente.' }
            if ($faltaGit) { Write-Aviso 'Falta o git.' }
            $tentativas++
            if ($tentativas -gt 1 -and -not (Read-SimNao 'Ainda falta. Tentar de novo?' $true)) {
                Stop-Instalador 'Instalacao interrompida no passo 1. Nada foi instalado.' @(
                    'Quando o Python 3.11+ e o git estiverem instalados, rode o instalador de novo.')
            }
            Install-Requisitos $faltaPy $faltaGit
        }
    }

    # --------------------------------------- passo 2: baixar e instalar

    function Step-Instalar([string]$Modo) {
        Write-Titulo 'Passo 2 de 6 - baixar e instalar'
        if ($Modo -eq 'novo') {
            Write-Info "Baixando o projeto para $Destino ..."
            & git clone $RepoUrl $Destino
            if ($LASTEXITCODE -ne 0) {
                Stop-Instalador 'O git nao conseguiu baixar o projeto.' @('Confira a internet e rode o instalador de novo.')
            }
        } elseif (Test-Path -LiteralPath (Join-Path $Destino '.git')) {
            Write-Info "Atualizando o projeto em $Destino ..."
            & git -C $Destino pull --ff-only
            if ($LASTEXITCODE -ne 0) {
                Write-Aviso 'Nao consegui atualizar (sem internet, ou ha mudancas locais). Sigo com a versao que ja esta ai.'
            }
        }
        Write-Ok "projeto em $Destino"

        Write-Info 'Agora, um ambiente isolado (venv: uma pasta com um Python so do projeto, que'
        Write-Info "nao mexe no Python nem nos programas do computador) em $Venv."
        $venvOk = $false
        if (Test-Path -LiteralPath $VenvPy) {
            & $VenvPy -c 'import sys' *> $null
            $venvOk = ($LASTEXITCODE -eq 0)
        }
        if ($venvOk) {
            Write-Ok 'o ambiente isolado ja existia'
        } else {
            # Um venv cujo Python sumiu nao tem conserto por dentro: recria-se.
            if (Test-Path -LiteralPath $Venv) { Remove-Item -LiteralPath $Venv -Recurse -Force }
            & $Estado.Py -m venv $Venv
            if ($LASTEXITCODE -ne 0) {
                Stop-Instalador "Nao consegui criar o ambiente isolado em $Venv." @('A mensagem do Python esta logo acima.')
            }
            Write-Ok 'ambiente isolado criado'
        }

        Write-Info 'Instalando o usp-mcp nele. Baixa as dependencias, e pode levar um minuto...'
        & $VenvPy -m pip install --disable-pip-version-check --quiet -e $Destino
        if ($LASTEXITCODE -ne 0) { Stop-Instalador 'A instalacao do pacote falhou (a mensagem do pip esta acima).' }
        foreach ($nome in ($Servidores + 'token')) {
            if (-not (Test-Path -LiteralPath (Join-Path $VenvScripts "usp-mcp-$nome.exe"))) {
                Stop-Instalador "A instalacao terminou, mas nao criou o comando usp-mcp-$nome.exe." @(
                    "Abra uma issue com a saida acima: $UrlIssues")
            }
        }
        Write-Ok 'instalados: usp-mcp-rucard, usp-mcp-jupiter, usp-mcp-moodle e usp-mcp-token'

        $arquivoEnv = Join-Path $Destino '.env'
        if (Test-Path -LiteralPath $arquivoEnv) {
            Write-Ok 'o arquivo de configuracao (.env) ja existia, e ficou como estava'
        } else {
            Copy-Item -LiteralPath (Join-Path $Destino '.env.example') -Destination $arquivoEnv
            Write-Ok "criei o arquivo de configuracao $arquivoEnv"
        }
    }

    # --------------------------------------------- passo 3: conferir

    function Step-Conferir {
        Write-Titulo 'Passo 3 de 6 - conferir os tres servidores'
        Write-Info 'Uma conferencia que nao usa internet nem a chave: lista as ferramentas e'
        Write-Info 'olha a configuracao.'
        foreach ($s in $Servidores) {
            $r = Get-AutoVerificacao $s
            if ($r.Codigo -eq 0) {
                Write-Ok "usp-$s"
            } else {
                Write-Host $r.Saida
                Stop-Instalador "A conferencia do usp-$s falhou (a saida esta acima)." @(
                    "Se nao souber o que fazer, abra uma issue com essa saida: $UrlIssues")
            }
        }
        if (Test-ChavePresente) {
            Write-Ok 'a chave do e-Disciplinas ja esta configurada'
        } else {
            Write-Info 'O usp-moodle avisa que a chave do e-Disciplinas (MOODLE_TOKEN) esta AUSENTE.'
            Write-Info 'E o esperado: ela e o passo 5.'
        }
    }

    # -------------------------------------------- passo 4: registrar

    function Show-RegistroManual {
        Write-Info ''
        Write-Info 'Quando tiver o Claude Code, rode o instalador de novo, ou estes tres comandos:'
        Write-Info ''
        foreach ($s in $Servidores) {
            Write-Info "    claude mcp add usp-$s --scope user -- $(Join-Path $VenvScripts "usp-mcp-$s.exe")"
        }
        Write-Info ''
        Write-Info 'No Claude Desktop (o chat no aplicativo de computador), a configuracao mora no arquivo'
        Write-Info "    $(Join-Path $env:APPDATA 'Claude\claude_desktop_config.json')"
        Write-Info 'e as tres linhas abaixo entram dentro do "mcpServers". Dentro de JSON, cada barra'
        Write-Info 'invertida se escreve dobrada. Se o arquivo estiver vazio:'
        Write-Info ''
        Write-Info '    {'
        Write-Info '      "mcpServers": {'
        for ($i = 0; $i -lt $Servidores.Count; $i++) {
            $s = $Servidores[$i]
            $json = (Join-Path $VenvScripts "usp-mcp-$s.exe").Replace('\', '\\')
            if ($i -lt $Servidores.Count - 1) { $virgula = ',' } else { $virgula = '' }
            Write-Info "        `"usp-$s`": { `"command`": `"$json`" }$virgula"
        }
        Write-Info '      }'
        Write-Info '    }'
        Write-Info ''
        Write-Info 'Se ele ja tiver alguma coisa, nao troque o conteudo: acrescente as tres linhas'
        Write-Info 'usp- dentro do "mcpServers" que ja existe, separadas por virgula. A secao'
        Write-Info 'Instalando do README explica com calma.'
    }

    function Step-Registrar {
        Write-Titulo 'Passo 4 de 6 - conectar ao Claude Code'
        Write-Info 'O assistente precisa saber que os tres servidores existem. MCP e o padrao que'
        Write-Info 'os assistentes usam para falar com ferramentas como estas.'

        $Estado.Claude = Find-Claude
        if (-not $Estado.Claude) {
            $Estado.Registro = 'nenhum'
            Write-Aviso 'Nao achei o Claude Code (o comando claude) neste computador.'
            Show-RegistroManual
            return
        }

        Write-Info 'Registrando no escopo de usuario, que faz o registro valer em qualquer pasta,'
        Write-Info 'e nao so nesta.'
        foreach ($s in $Servidores) {
            $exe = Join-Path $VenvScripts "usp-mcp-$s.exe"
            # Remover antes faz a mesma linha servir para instalar e para reparar:
            # o `add` recusa um nome que ja existe.
            & $Estado.Claude mcp remove "usp-$s" --scope user *> $null
            & $Estado.Claude mcp add "usp-$s" --scope user -- $exe | Out-Null
            if ($LASTEXITCODE -ne 0) {
                Stop-Instalador "O Claude Code recusou o registro do usp-$s (a mensagem esta acima)."
            }
            Write-Ok "usp-$s"
        }
        $Estado.Registro = 'claude'
    }

    # ------------------------------------------------ passo 5: a chave

    function Step-Chave {
        Write-Titulo 'Passo 5 de 6 - a chave do e-Disciplinas'
        Write-Info 'Bandejao e JupiterWeb ja funcionam. O e-Disciplinas mostra as SUAS'
        Write-Info 'disciplinas, entao precisa de uma chave pessoal (token: uma senha so para'
        Write-Info 'programas, que da para cancelar no site). Ela fica so neste computador, no'
        Write-Info 'arquivo .env, e nunca aparece na tela.'

        if (Test-ChavePresente) {
            if (-not (Read-SimNao 'Ja existe uma chave guardada. Quer trocar por uma nova?' $false)) {
                Write-Ok 'mantive a chave que ja estava'
                return
            }
        } elseif (-not (Read-SimNao 'Obter a chave agora? Leva uns dois minutos, no navegador logado na Senha Unica.' $true)) {
            Write-Info 'Tudo bem. Quando quiser, rode:'
            Write-Info "    & `"$Token`""
            return
        }

        Write-Info ''
        Write-Info 'O programa da chave guia um passo por vez. O que importa na pagina que ele abre'
        Write-Info 'e o link azul "Clique aqui se a aplicacao nao abrir automaticamente": clique nele'
        Write-Info 'com o botao DIREITO e escolha "copiar endereco do link". O botao esquerdo nao'
        Write-Info 'copia nada, so tenta abrir o aplicativo do Moodle.'
        & $Token
        if ($LASTEXITCODE -eq 0) {
            Write-Ok 'o programa da chave terminou'
        } else {
            Write-Aviso 'O programa da chave terminou sem guardar. Se ele encerrou sem receber o'
            Write-Aviso 'endereco, copie o endereco do link azul e rode, aqui no PowerShell:'
            Write-Info "    Get-Clipboard | & `"$Token`""
        }
    }

    # ------------------------------------------------- passo 6: o resumo

    function Step-Resumo {
        Write-Titulo 'Passo 6 de 6 - conferencia final'
        if (Test-ChavePresente) {
            Write-Ok 'e-Disciplinas: a chave esta presente'
        } else {
            Write-Aviso "e-Disciplinas: ainda sem chave. Quando quiser:  & `"$Token`""
        }

        Write-Titulo "Pronto. O usp-mcp esta instalado em $Destino."
        if ($Estado.Registro -eq 'claude') {
            Write-Info 'Feche e abra o Claude Code: e ai que os tres servidores passam a existir para'
            Write-Info 'ele. Abra-o em qualquer pasta que nao seja a do projeto: la dentro o arquivo'
            Write-Info '.mcp.json registra os servidores de um segundo jeito, que no Windows nao'
            Write-Info 'funciona (o README explica). Depois pergunte: "o que tem no bandejao hoje?"'
        } else {
            Write-Info 'Falta conectar a um assistente: os comandos estao no passo 4, acima.'
        }
        Write-Info ''
        Write-Info 'Para atualizar, reparar ou desinstalar, rode o instalador de novo:'
        $local = Join-Path $Destino 'install.ps1'
        if (Test-Path -LiteralPath $local) {
            Write-Info "    powershell -ExecutionPolicy Bypass -File `"$local`""
        } else {
            Write-Info "    irm $UrlInstalador | iex"
        }
    }

    # ------------------------------------------------------- desinstalar

    function Invoke-Desinstalar {
        Write-Titulo 'Desinstalar o usp-mcp'

        # Ja conferido antes; repetido aqui porque e a linha antes do Remove-Item.
        if (-not (Test-Nosso)) { Stop-Instalador "$Destino nao e uma instalacao do usp-mcp. Nao vou apagar nada." }
        $resolvido = (Resolve-Path -LiteralPath $Destino).Path.TrimEnd('\')
        if ($resolvido -eq $HOME.TrimEnd('\') -or $resolvido.Length -le 3) {
            Stop-Instalador "Recuso apagar '$Destino'."
        }
        Assert-NadaRodando 'desinstalar'

        if (Test-Path -LiteralPath (Join-Path $Destino '.git')) {
            $mudancas = @(& git -C $Destino status --porcelain 2>$null).Count
            if ($mudancas -gt 0) {
                Write-Aviso "Atencao: a pasta tem $mudancas arquivo(s) do codigo modificados ou novos, que nao"
                Write-Aviso 'estao no GitHub. Eles vao ser apagados junto.'
            }
        }

        $cache = Join-Path $HOME '.cache\usp-mcp'
        $apagarCache = $false
        if (Test-Path -LiteralPath $cache) {
            Write-Info "Os arquivos que o usp-mcp baixou do e-Disciplinas ficam em $cache."
            $apagarCache = Read-SimNao 'Apagar esses arquivos baixados tambem?' $false
        }

        $claude = Find-Claude
        Write-Info ''
        Write-Info 'Vou:'
        if ($claude) { Write-Info '  - tirar usp-rucard, usp-jupiter e usp-moodle do Claude Code' }
        Write-Info "  - apagar $Destino, com o programa e o .env (onde fica a sua chave)"
        if ($apagarCache) { Write-Info "  - apagar $cache" }
        if (-not (Read-SimNao 'Confirma a desinstalacao?' $false)) {
            Write-Info 'Nada foi apagado.'
            return
        }

        if ($claude) {
            foreach ($s in $Servidores) {
                & $claude mcp remove "usp-$s" --scope user *> $null
                if ($LASTEXITCODE -eq 0) { Write-Ok "usp-$s saiu do Claude Code" }
                else { Write-Info "usp-$s nao estava registrado no Claude Code" }
            }
        }

        Set-Location $HOME
        try {
            # O .venv primeiro: e o que pode estar preso. Se ele falhar, o resto
            # (pyproject.toml incluido) continua la, e rodar de novo funciona.
            if (Test-Path -LiteralPath $Venv) { Remove-Item -LiteralPath $Venv -Recurse -Force -ErrorAction Stop }
            Remove-Item -LiteralPath $Destino -Recurse -Force -ErrorAction Stop
        } catch {
            Stop-Instalador "Nao consegui apagar $Destino." @(
                'Algum arquivo esta em uso. Feche o Claude e o que mais estiver aberto nessa pasta, e rode de novo.',
                "Detalhe: $($_.Exception.Message)")
        }
        Write-Ok "apaguei $Destino"
        if ($apagarCache) {
            Remove-Item -LiteralPath $cache -Recurse -Force -ErrorAction SilentlyContinue
            Write-Ok "apaguei $cache"
        }

        Write-Info ''
        Write-Info 'A chave continua valendo no e-Disciplinas ate vencer. Para cancela-la agora,'
        Write-Info 'com o navegador logado: https://edisciplinas.usp.br/user/managetoken.php'
        Write-Info 'Se o Claude estava aberto, feche e abra para ele esquecer os tres servidores.'
    }

    # ------------------------------------------------------------ inicio

    if ($Ajuda) {
        Write-Host 'Instalador do usp-mcp para Windows.'
        Write-Host ''
        Write-Host 'Uso:'
        Write-Host '  powershell -ExecutionPolicy Bypass -File .\install.ps1               instala; se ja'
        Write-Host '      estiver instalado, oferece atualizar e reparar, ou desinstalar'
        Write-Host '  powershell -ExecutionPolicy Bypass -File .\install.ps1 -Desinstalar  desinstala'
        Write-Host ''
        Write-Host 'Pela internet, sem baixar antes:'
        Write-Host "  irm $UrlInstalador | iex"
        Write-Host ''
        Write-Host 'Onde instala: $HOME\usp-mcp. Para outro lugar, defina $env:USP_MCP_DIR antes.'
        Write-Host 'No Mac e no Linux o instalador e o install.sh.'
        return
    }

    if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) {
        Stop-Instalador 'Este instalador e para Windows. No Mac e no Linux, rode no Terminal:' @(
            '  curl -fsSL https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.sh | bash')
    }

    Write-Titulo 'usp-mcp - instalador para Windows'
    Write-Info 'Projeto nao-oficial, sem vinculo com a USP.'

    if ((Test-Path -LiteralPath $Destino) -and -not (Test-PastaVazia $Destino)) {
        if (-not (Test-Nosso)) {
            Stop-Instalador "Ja existe $Destino, e nao e uma instalacao do usp-mcp." @(
                'Nao vou mexer nela. Mova essa pasta, ou instale em outro lugar:',
                '  $env:USP_MCP_DIR = "C:\outro\caminho"; e rode o instalador de novo')
        }
        if ($Desinstalar) { Invoke-Desinstalar; return }
        Write-Info ''
        Write-Info "O usp-mcp ja esta instalado em $Destino."
        Write-Info ''
        Write-Info '1) Atualizar e reparar: baixa a versao nova e refaz o que faltar, sem mexer na chave'
        Write-Info '2) Desinstalar'
        Write-Info '3) Sair sem fazer nada'
        $escolha = Read-Escolha 3
        if ($escolha -eq 2) { Invoke-Desinstalar; return }
        if ($escolha -eq 3) { Write-Info 'Nada foi feito.'; return }
        $modo = 'reparar'
        Assert-NadaRodando 'atualizar'
    } else {
        if ($Desinstalar) {
            Write-Info "Nao ha instalacao do usp-mcp em $Destino. Nada a desinstalar."
            return
        }
        $modo = 'novo'
        Write-Info ''
        Write-Info "Vou instalar o usp-mcp em $Destino, em seis passos:"
        Write-Info '  1. conferir o Python e o git, e oferecer instalar o que faltar'
        Write-Info '  2. baixar o projeto e instalar num ambiente isolado'
        Write-Info '  3. conferir os tres servidores, sem internet e sem chave'
        Write-Info '  4. conectar ao Claude Code'
        Write-Info '  5. obter a chave do e-Disciplinas, se voce quiser'
        Write-Info '  6. conferencia final'
        Write-Info 'Programas do sistema so sao instalados se voce disser sim. Para desfazer tudo,'
        Write-Info 'rode o instalador de novo e escolha desinstalar.'
        if (-not (Read-SimNao 'Comecar?' $true)) { Write-Info 'Nada foi feito.'; return }
    }

    Step-Requisitos
    Step-Instalar $modo
    Step-Conferir
    Step-Registrar
    Step-Chave
    Step-Resumo
}

# A ultima linha, e a unica que executa alguma coisa (ver o cabecalho).
try {
    Invoke-UspMcpInstalador -Desinstalar ([bool]$Desinstalar) -Ajuda ([bool]$Ajuda)
} catch {
    if ("$($_.Exception.Message)" -ne 'usp-mcp-instalador-falhou') {
        Write-Host ''
        Write-Host "  [x] Erro inesperado: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host '      Se puder, abra uma issue com esta mensagem: https://github.com/CaioCastro1/usp-mcp/issues'
    }
}
