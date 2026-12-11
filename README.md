# Plex Media Organizer (qBittorrent → Plex)

Automação em **Python 3.10+** (sem dependências externas obrigatórias — apenas biblioteca padrão) para monitorar periodicamente sua pasta de downloads do qBittorrent, identificar filmes e séries, consultar metadados oficiais em **pt-BR** no TMDB, renomear seguindo a arquitetura recomendada pelo **Plex Media Server** e transferir vídeos e legendas com segurança para biblioteca local ou compartilhamento de rede (NAS/SMB).

Funciona nativamente tanto no **Windows** (Agendador de Tarefas) quanto no **Ubuntu Server / Linux** (`systemd` timer ou `cron`).

--- 

## Principais recursos

- **Zero dependências externas**: roda direto com Python 3.10+ puro.
- **Identificação inteligente (Releases nacionais e internacionais)**:
  - Limpa tags técnicas (`1080p`, `2160p`, `WEB-DL`, `BluRay`, `DUAL`, `DUBLADO`, `x265`, `HDR10+`, prefixos de trackers como `WWW.BLUDV.TV`, etc.).
  - Preserva títulos numéricos (`1917`, `Blade Runner 2049`, `2001: A Space Odyssey`).
  - Detecta edições especiais em inglês e português (`Extended`, `Estendido`, `Director's Cut`, `Corte do Diretor`, `IMAX`, `Remastered`, `Remasterizado`, etc.) e aplica a tag oficial `{edition-...}` do Plex.
  - Suporta séries em múltiplos formatos (`S01E01`, `S01E01E02`, `S01E01-E03`, `1x02`, `T01E02`, pastas `Season 01` / `Temporada 01` e `Specials` para temporada `00`).
- **Integração com TMDB (com cache local e fallback offline)**:
  - Busca título oficial e ano em **pt-BR** (com fallback em `en-US` para títulos de episódios sem tradução) e adiciona `{tmdb-ID}` para pareamento exato no Plex.
  - Aceita **Chave da API (v3)** ou **Token de Leitura da API (v4)** automaticamente.
  - Se estiver sem internet ou sem chave configurada, continua funcionando em modo offline usando o parser local.
- **Transferência segura e rápida**:
  - **Mesmo disco/partição** (`same_filesystem_fast_move: true`): movimentação atômica instantânea via `os.replace`.
  - **Entre discos ou pela rede SMB/NAS**: copia em blocos de 4 MB para arquivo temporário `.part_transfer`, valida a integridade via **SHA-256** (ou tamanho), faz troca atômica e **só então** remove a origem.
- **Legendas externas**: detecta legendas na mesma pasta ou em subpastas (`Subs/`, `Subtitles/`, `Legendas/`), identifica idioma (`pt-BR`, `pt`, `en`, `es`, etc.) e flags (`.forced`, `.sdh`).
- **Proteções contra downloads incompletos**:
  - Ignora pastas configuradas (`temp/`, `plex_organizer/`, `@eaDir`, etc.), extensões temporárias (`.!qB`, `.part`, `.crdownload`, etc. — *case-insensitive*), amostras (`Sample`/`Trailer`), arquivos pequenos (`< 30 MB`) e arquivos modificados nos últimos 60 segundos.
  - **Lock de instância única**: impede sobreposição caso uma transferência demore mais que o intervalo agendado.
  - **Política de conflito `skip`**: nunca sobrescreve arquivos que já existam no destino.
  - **Limpeza automática**: após mover vídeos e legendas com sucesso, remove arquivos residuais (`.nfo`, `.url`, `.txt`, propagandas pequenas) e pastas vazias do torrent.

---

## Exemplos de organização gerada

| Tipo | Arquivo de origem (exemplo) | Destino gerado para o Plex |
| :--- | :--- | :--- |
| **Filme** | `O.Senhor.dos.Anéis.As.Duas.Torres.Estendido.2002.1080p.mkv` | `movies/O Senhor dos Anéis - As Duas Torres (2002) {tmdb-121}/O Senhor dos Anéis - As Duas Torres (2002) {tmdb-121} {edition-Extended}.mkv` |
| **Filme (IMAX)** | `The Odyssey (2026) IMAX 1080p.mkv` | `movies/A Odisseia (2026) {tmdb-1368337}/A Odisseia (2026) {tmdb-1368337} {edition-IMAX}.mkv` |
| **Série** | `Breaking.Bad.S01E01.1080p.BluRay.mkv` | `tv/Breaking Bad (2008) {tmdb-1396}/Season 01/Breaking Bad (2008) - S01E01 - Piloto.mkv` |
| **Multi-episódio** | `Doctor.Who.2005.S00E01-E02.mp4` | `tv/Doctor Who (2005) {tmdb-57243}/Specials/Doctor Who (2005) - S00E01-E02.mp4` |
| **Legendas** | `Subs/Brazilian.forced.srt` | `... {tmdb-...}.pt-BR.forced.srt` |

---

## Estrutura do projeto

```text
plex_organizer/
├── run.py                          # Ponto de entrada CLI (--dry-run, --no-tmdb, --verbose)
├── config.example.json             # Modelo de configuração para Windows
├── config.ubuntu.example.json      # Modelo de configuração para Ubuntu Server / Linux
├── plex_organizer/
│   ├── config.py                   # Carregamento e validação de configurações e variáveis de ambiente
│   ├── parser.py                   # Extração de título, ano, temporada, episódios e edições
│   ├── tmdb.py                     # Cliente TMDB v3/v4 com cache local em JSON
│   ├── plex_naming.py              # Regras de nomenclatura e sanitização Windows/SMB/Linux
│   ├── subtitles.py                # Detecção de legendas, idiomas e flags (.forced, .sdh)
│   ├── transfer.py                 # Movimentação atômica / cópia SHA-256 e limpeza pós-transferência
│   ├── lock.py                     # Lock de instância única por PID (Windows e POSIX/Linux)
│   └── organizer.py                # Orquestração completa da execução
├── scripts/
│   ├── run_now.ps1                 # Execução manual no Windows
│   ├── install_task.ps1            # Instala tarefa periódica no Agendador de Tarefas (Windows)
│   ├── uninstall_task.ps1          # Remove a tarefa agendada no Windows
│   └── ubuntu/
│       ├── run_now.sh              # Execução manual no Ubuntu/Linux
│       ├── install_systemd.sh      # Instala serviço + timer no systemd (Ubuntu)
│       └── uninstall_systemd.sh    # Remove serviço + timer do systemd (Ubuntu)
└── tests/
    └── test_organizer.py           # Suíte de testes unitários e de integração
```

---

## Passo 1: Obter sua chave gratuita do TMDB (recomendado)

1. Crie uma conta gratuita em <https://www.themoviedb.org/>.
2. Acesse **Configurações → API**.
3. Copie o **Token de Leitura da API (v4)** (recomendado) ou a **Chave da API (v3)** — o app detecta e usa ambos automaticamente.
4. Cole no campo `"tmdb_api_key"` do seu `config.json` (ou defina a variável de ambiente `TMDB_API_KEY`).

> **Segurança:** o arquivo `config.json` está listado no `.gitignore` para evitar que sua chave do TMDB e seus caminhos locais sejam enviados ao GitHub.

---

## Uso no Windows

### 1. Pré-requisitos
Instale o Python 3.10+ (se ainda não tiver) no PowerShell:

```powershell
winget install Python.Python.3.12
```

Reabra o terminal após instalar e confirme com `python --version`.

### 2. Configurar
Na pasta do projeto, copie o modelo e edite com seus caminhos e token do TMDB:

```powershell
Copy-Item config.example.json config.json
notepad config.json
```

> **Dica para NAS/SMB no Windows:** abra `\\SEU-NAS\Library` no Explorador de Arquivos uma vez e marque *"Lembrar minhas credenciais"* para que o Agendador de Tarefas tenha acesso automático em segundo plano.

### 3. Simular sem mover arquivos (`--dry-run`)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_now.ps1 -DryRun -VerboseLog
```

### 4. Executar manualmente ou agendar a cada 15 minutos

```powershell
# Execução manual real
powershell -ExecutionPolicy Bypass -File .\scripts\run_now.ps1 -VerboseLog

# Agendar no Agendador de Tarefas do Windows (roda oculto com pythonw.exe a cada 15 min)
powershell -ExecutionPolicy Bypass -File .\scripts\install_task.ps1 -IntervalMinutes 15

# Remover agendamento, se desejar
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_task.ps1
```

---

## Uso no Ubuntu Server / Linux

### 1. Instalar requisitos

```bash
sudo apt update && sudo apt install -y python3 cifs-utils
```
*(O pacote `cifs-utils` só é necessário se a biblioteca do Plex estiver em um compartilhamento SMB remoto; se tudo estiver no mesmo servidor, apenas `python3` basta.)*

### 2. (Opcional) Montar compartilhamento NAS SMB via `/etc/fstab`
Se os filmes/séries ficarem em um NAS remoto (ex: `//192.168.1.100/Library`), monte em `/mnt/library` para que o serviço `systemd` acesse no boot:

```bash
sudo mkdir -p /mnt/library
sudo tee /etc/smbcredentials >/dev/null <<'EOF'
username=SEU_USUARIO_NAS
password=SUA_SENHA_NAS
EOF
sudo chmod 600 /etc/smbcredentials
```

Adicione a linha abaixo no `/etc/fstab` (ajuste `uid`/`gid` conforme `id -u` / `id -g`):

```text
//192.168.1.100/Library /mnt/library cifs credentials=/etc/smbcredentials,_netdev,nofail,iocharset=utf8,uid=1000,gid=1000,file_mode=0664,dir_mode=0775 0 0
```

Aplique a montagem e teste:

```bash
sudo mount -a
ls /mnt/library
```

> **Mesmo servidor / mesmo HD:** se os downloads do qBittorrent e as pastas do Plex estiverem na mesma partição (ex: `/media/hd/torrents` e `/media/hd/library/movies`), o app move os arquivos instantaneamente sem cópia extra (`same_filesystem_fast_move: true`).

### 3. Configurar e testar (`--dry-run`)

```bash
cd /opt/plex_organizer
cp config.ubuntu.example.json config.json
nano config.json          # ajuste source_dir, movies_dir, tv_dir e tmdb_api_key
chmod 600 config.json     # protege seu token do TMDB
chmod +x run.py scripts/ubuntu/*.sh

./scripts/ubuntu/run_now.sh --dry-run -v
```

### 4. Executar e agendar com `systemd` (recomendado)

```bash
# Execução manual real
./scripts/ubuntu/run_now.sh -v

# Instalar timer automático a cada 15 minutos (sistema)
sudo bash scripts/ubuntu/install_systemd.sh --interval 15

# Ou instalar apenas para o usuário atual (sem sudo)
bash scripts/ubuntu/install_systemd.sh --user-unit --interval 15
```

Comandos úteis para acompanhar e gerenciar o serviço:

```bash
systemctl list-timers plex-organizer.timer
journalctl -u plex-organizer.service -n 50 --no-pager
sudo bash scripts/ubuntu/uninstall_systemd.sh
```

Alternativa via `cron` (`crontab -e`):

```cron
*/15 * * * * /opt/plex_organizer/scripts/ubuntu/run_now.sh >/dev/null 2>&1
```

---

## Referência de configuração (`config.json`)

| Chave | Padrão | Descrição |
| :--- | :--- | :--- |
| `source_dir` | — | Pasta monitorada onde o qBittorrent salva downloads concluídos |
| `movies_dir` | — | Pasta raiz de filmes do Plex |
| `tv_dir` | — | Pasta raiz de séries do Plex |
| `tmdb_api_key` | `""` | Chave v3 ou Token v4 do TMDB (pode usar `TMDB_API_KEY`) |
| `tmdb_language` | `"pt-BR"` | Idioma principal para títulos e nomes de episódios |
| `tmdb_fallback_language` | `"en-US"` | Idioma de fallback caso o episódio não tenha tradução |
| `include_tmdb_tag` | `true` | Inclui `{tmdb-ID}` nas pastas/arquivos para pareamento exato no Plex |
| `include_episode_title` | `true` | Inclui o título do episódio no nome do arquivo (`S01E01 - Título`) |
| `transfer_subtitles` | `true` | Transfere e padroniza legendas externas associadas |
| `verify_integrity` | `"sha256"` | `"sha256"` (máxima segurança) ou `"size"` (mais rápido em 4K via rede) |
| `same_filesystem_fast_move` | `true` | Movimentação atômica instantânea quando origem e destino estão no mesmo disco |
| `dir_permissions` / `file_permissions` | `"0755"` / `"0644"` | *(Linux)* Permissões aplicadas nas pastas e arquivos criados |
| `conflict_policy` | `"skip"` | `"skip"` (não sobrescreve destino existente) ou `"overwrite"` |
| `min_video_size_mb` | `30` | Ignora vídeos menores que este limite (propagandas/amostras) |
| `min_file_age_seconds` | `60` | Tempo mínimo desde a última modificação antes de mover |
| `ignored_dirs` | `["temp", ...]` | Pastas ignoradas na varredura |
| `cleanup_empty_dirs` / `cleanup_junk_files` | `true` | Limpa `.nfo`/`.url`/restos e pastas vazias após mover |

### Argumentos da CLI (`run.py`) e variáveis de ambiente

```bash
python3 run.py [--dry-run] [--no-tmdb] [--config /caminho/config.json] [-v]
```

- `--dry-run`: simula tudo sem mover nem apagar arquivos.
- `--no-tmdb`: força modo offline usando apenas o parser local.
- `--config`: aponta para um arquivo de configuração alternativo.
- `-v` / `--verbose`: ativa logs detalhados (`DEBUG`).
- **Variáveis de ambiente suportadas**: `TMDB_API_KEY`, `TMDB_ACCESS_TOKEN`, `PLEX_ORG_CONFIG`, `PLEX_ORG_SOURCE_DIR`, `PLEX_ORG_MOVIES_DIR`, `PLEX_ORG_TV_DIR`.

---

## Executar os testes automatizados

```bash
python3 -m unittest discover -s tests -v
```
*(No Windows, use `python -m unittest discover -s tests -v`.)*

---

## Dicas e solução de problemas

- **qBittorrent ainda fazendo seed**: mantenha os downloads em andamento em uma subpasta ignorada (ex: `temp/` em *Opções → Downloads → Manter torrents incompletos em*). Se o arquivo estiver bloqueado em seed no Windows, o app conclui a cópia verificada no destino e registra aviso no log sem perder dados.
- **Permissões do Plex no Linux**: o modelo `config.ubuntu.example.json` já define `0755` para pastas e `0644` para arquivos para que o usuário `plex` consiga ler tudo sem ajustes manuais.
- **Logs**: armazenados automaticamente em `logs/plex_organizer.log` com rotação automática (até 5 arquivos de 5 MB).
