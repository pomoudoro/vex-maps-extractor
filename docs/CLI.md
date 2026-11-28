# Linha de comando

[← voltar ao README](../README.md)

Referência completa do CLI: coleta, tiling, auditoria, enriquecimento, diff e merge. Para instalar, veja o [Início rápido](../README.md#início-rápido). Os comandos usam o Python do `.venv`, criado pelo `instalar.bat` com todas as dependências.

Todos os comandos abaixo devem ser executados **na raiz do projeto**.

## Canário (sempre o primeiro passo)

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria `
  --cidades "Campinas,Santos,Sao Carlos,Pederneiras" `
  --concurrency 4 --rate 2.5 `
  --out out/canario-SP-pizzaria

.venv\Scripts\python.exe verify.py --out out/canario-SP-pizzaria --uf SP --strict --parcial
```

O canário valida Chrome, template, paginação, consultas extras e escrita antes de uma varredura grande.

## Varredura de uma UF

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria `
  --concurrency 4 --rate 2.5 `
  --out out/batch-SP-pizzaria-v2
```

- `--concurrency 4`: quatro fetches simultâneos por worker.
- `--rate 2.5`: limite **global** de requisições por segundo. É o parâmetro que realmente controla o ritmo.
- `--workers 1`: com um único IP, mais workers não aceleram; use apenas com múltiplos IPs/proxies.

`--uf` também aceita nome de estado e região (`norte`, `nordeste`, `sudeste`,
`sul`, `centro-oeste`, ou `N`/`NE`/`S`/`CO`). `SE` continua sendo Sergipe.

Para buscar mais de um termo na mesma varredura, separe por vírgula (até 8). Cada termo roda uma passada completa no mesmo `--out` e o resultado é consolidado uma única vez:

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo "pizzaria,hamburgueria" `
  --out out/batch-SP-pizzaria+hamburgueria-v2
```

Em multi-termo, `--limite` vale **por termo** (limita as cidades de cada passada, não o total). O checkpoint fica por termo (`_progresso-<slug>.db/.json`), as pastas de cidade recebem o sufixo do termo (`<uf>-<slug-cidade>-<slug-termo>`), `--consolidar`/`--refazer` valem para todos os termos, `--tiling` não é suportado e o `_resumo.json` expõe `"termos": [...]`.

## Tiling nas cidades grandes

Depois da varredura, rode o mesmo comando com `--tiling`:

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria `
  --out out/batch-SP-pizzaria-v2 --tiling
```

Por padrão, entram no tiling cidades com **100+ lugares**. O motor cobre o polígono do IBGE com tiles de 12 km e divide os tiles que retornam 100+ lugares.

## Auditoria

```powershell
.venv\Scripts\python.exe verify.py --out out/batch-SP-pizzaria-v2 --uf SP --termo pizzaria --strict
```

`--strict` falha em avisos e cidades faltantes. Use `--parcial` em canários para não tratar cidades não executadas como problema.

## Retomar, refazer e consolidar

Os dois passos são retomáveis: interrompa com `Ctrl+C` e rode **o mesmo comando** novamente.

```powershell
# retomar de onde parou
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2

# rodar apenas por uma janela de tempo
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --max-minutos 60

# refazer cidades específicas (zera o checkpoint delas)
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 `
  --cidades "Santos,Guaruja" --refazer

# apenas reconsolidar CSVs/JSONL, sem fazer requisições
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --consolidar
```

Ao final da coleta, `--baseline <coleta-anterior>` compara com a coleta anterior e grava `_alertas.json` no dataset; `--alerta-minimo N` (padrão `1`) define quantos novos+removidos disparam o alerta (`DATA_CONTRACT.md` §7.3).

## Menu interativo

```powershell
.venv\Scripts\python.exe main.py
```

O menu lista as UFs e os municípios numerados:

- **um número** → busca só aquela cidade com o motor v1 (DOM);
- **vários números** (`3,17,40`) ou **`0`** (todos) → motor v2 com tiling, em `out/batch-UF-termo-v2`.

## Motor v1 em lote

```powershell
.venv\Scripts\python.exe batch.py --uf SP --termo pizzaria --limite 20 --detalhes 0
.venv\Scripts\python.exe batch.py --uf SP --termo pizzaria --cidades "Campinas,Santos"
.venv\Scripts\python.exe batch.py --uf SP --termo pizzaria --consolidar
```

Para o dia a dia, prefira o motor v2. O `batch.py` fica disponível para reprocessar ou comparar resultados da v1.

## Enriquecimento de contatos

Sobre um dataset já coletado, o enriquecedor visita os sites das empresas e grava os contatos em um sidecar, sem alterar os arquivos brutos:

```powershell
python -m maps_v2.enrich --help

python -m maps_v2.enrich --out out/batch-SP-pizzaria-v2 --workers 8
```

- `--out` (obrigatório): pasta de um dataset já coletado.
- `--workers 8`: threads simultâneas (padrão `8`).
- `--max-sites N`: limita quantos sites distintos são visitados nesta execução (`0` = todos).
- `--somente-sem-email`: pula lugares que já têm e-mail no cache (ignorado com `--refazer`).
- `--refazer`: ignora o cache e busca de novo.
- `--ttl-dias 90`: validade do cache em dias.
- `--max-paginas 5`: máximo de páginas por site, incluindo a homepage.
- `--place-ids-arquivo ids.txt`: só os lugares listados (um `place_id` por linha). A interface usa isso para "só os filtrados".
- `--dry-run`: lista os sites que seriam processados, sem buscar nem escrever.

A execução grava `_contatos.jsonl`, `_contatos.csv` e `_enriquecimento_resumo.json` na pasta do dataset; o cache fica em `_enriquecimento.db` na mesma pasta. O dataset bruto é somente leitura. Rodar de novo aproveita o cache dentro do TTL (`--ttl-dias`, padrão 90 dias); `--refazer` ignora o cache. `--max-sites` limita apenas os sites visitados nesta execução e **não apaga contatos já coletados de outros lugares**: o sidecar anterior é mesclado por `place_id` (ver [`DATA_CONTRACT.md`](DATA_CONTRACT.md) §2.10).

## Diff entre duas coletas

Compara dois `out_dir` por identidade de lugar (`place_id` ou `nome|endereco` normalizados) e mostra novos, removidos, alterados e iguais nos 10 campos do contrato. Campos voláteis (`coordenadas`, `ordem`, `termo`, `uf_endereco`) ficam de fora.

```powershell
.venv\Scripts\python.exe diff.py --antes out/batch-SP-pizzaria-v2 --depois out/batch-SP-pizzaria-v2-nova
.venv\Scripts\python.exe diff.py --antes A --depois B --saida C --json
```

Sem `--saida` nada é gravado; com `--saida` o comando grava `_diff.json` e `_diff.csv`. A API/UI expõem o mesmo diff (`maps_v2.diff`).

## Merge de coletas

Mescla duas ou mais coletas por identidade de lugar (`place_id` ou `nome|endereco` normalizados) e grava um dataset no layout do consolidado. A linha base de cada duplicado vem de `--preferir` (`mais-completo`, padrão; `ultima`; ou o índice 1-based da entrada); campos vazios da base são completados pelas outras entradas, salvo `--sem-preencher`.

```powershell
.venv\Scripts\python.exe merge.py --saida out/batch-SP-combinado-v2 out/batch-SP-pizzaria-v2 out/batch-SP-pizzaria-v2-nova
.venv\Scripts\python.exe merge.py --saida out/combinado A B --preferir 2 --sem-preencher
.venv\Scripts\python.exe merge.py --saida out/combinado A B --forcar --json
```

`--saida` é obrigatório e recebe `_lugares_unicos.jsonl`, `_lugares_unicos.csv`, `_resumo.json` e `_merge.json`; sem `--forcar` o comando recusa um destino com conteúdo e nunca sobrescreve dados. Cada linha registra em `fontes` os ids das entradas (CSV: `A|B`). Exit codes: `0` sucesso; `2` entrada inválida (menos de 2 coletas, ids repetidos, `--preferir` inválido, destino ocupado ou falha de escrita). A API expõe o mesmo motor em `POST /api/merge`.

## Parâmetros do motor v2

`.venv\Scripts\python.exe run_parallel.py --help` mostra todos. Os principais:

| Flag | Padrão | Observação |
|---|---|---|
| `--uf` | `SP` | UF alvo: sigla, nome, lista (`SP,RJ`), região (`norte`, `nordeste`, `sudeste`, `sul`, `centro-oeste` ou `N`/`NE`/`S`/`CO`) ou `all` (27 UFs). `SE` é Sergipe. |
| `--termo` | `pizzaria` | Termo(s) de busca separados por vírgula (até 8; cada um é uma passada). |
| `--out` | `out/batch-UF-termo-v2` | Pasta de saída (multi-termo: `out/batch-UF-t1+t2-v2`). |
| `--rate` | `2.5` | Requisições/s **globais**. É o limite real. |
| `--concurrency` | `4` | Fetches simultâneos por worker. |
| `--workers` | `1` | Processos Chrome; só ajuda com mais de um IP. |
| `--extras` | `{termo} {cidade}` | Consultas extras nas cidades pequenas, separadas por `;` (`{cidade}`, `{uf}`, `{termo}`). Termos com “pizza” usam também `pizza em {cidade}, {uf}` (padrão histórico). `""` desliga. |
| `--extras-ate` | `40` | Roda as extras só se a principal trouxer menos de N lugares. |
| `--v1-dir` | `out/batch-UF-termo` | Coleta v1 comparada no `_diff-v1-v2.csv`; ignorada se a pasta não existir. |
| `--tiling-min` | `100` | Cidades com ≥ N lugares entram no tiling. |
| `--tile-km` | `12` | Passo da grade inicial. |
| `--tile-min-km` | `1.5` | Menor passo do quadtree. |
| `--tile-split` | `100` | Divide o tile se ele devolver ≥ N lugares. |
| `--tiling-max-req` | `1500` | Orçamento de requisições por cidade por sessão. |
| `--cidades` | — | Lista de cidades separadas por vírgula; use `Nome (UF)` para desambiguar homônimos entre UFs. |
| `--limite` | `0` | Máximo de cidades nesta execução (global; em multi-termo, por termo). |
| `--max-minutos` | `0` | Para de pegar cidades após N minutos. |
| `--max-erros-seguidos` | `10` | Para com código `43` depois de N cidades seguidas com erro (Chrome fechado, sem rede); `0` desliga. Se o Chrome fechou, reabre uma vez antes. |
| `--refazer` | — | Reseta o checkpoint das cidades alvo (todos os termos). |
| `--consolidar` | — | Só consolida e sai (multi-termo: uma vez no fim, para todos os termos). Opção de CLI; o servidor de jobs não a envia. |
| `--tiling` | — | Tiling nas cidades grandes; incompatível com multi-termo. |
| `--tiling-reabrir` | — | Divide tiles já ok que ficaram cheios. |

Calibração usada como referência: `--tile-km 12`, `--tile-min-km 1.5`, `--tile-split 100`, `--tiling-min 100`. Tiles menores que 1,5 km acrescentam pouca cobertura por muitas requisições.

## Saída gerada

```text
out/batch-SP-pizzaria-v2/
  _filtrados.csv / .jsonl        places com o termo no nome/categoria, só com endereço na UF
  _pizzarias.csv / .jsonl        só quando o termo tem "pizza": mesmo recorte, nome legado
  _lugares_unicos.csv / .jsonl   todos os places, dedupe por place_id
  _lugares.csv / .jsonl          todas as ocorrências (place × cidade buscada)
  _cidades.csv                   resumo por cidade buscada
  _diff-v1-v2.csv                novo / mantido / alterado / removido vs v1
  _resumo.json                   totais, cobertura de campos, métricas, diff (+ "termos" em multi-termo)
  _progresso.db                  checkpoint SQLite (cidades, tiles, eventos; multi-termo: _progresso-<slug>.db)
  _progresso.json                export legível do checkpoint (multi-termo: _progresso-<slug>.json)
  _metricas-w1.jsonl             uma linha por requisição (tempo, status, novos)
  _log.txt
  <cidade>/index.json            places da cidade (+ "tiling" quando houve)
  <cidade>/run.json              consultas, páginas, tempo, avisos
  <cidade>/search/*.jsonl.gz     respostas brutas do endpoint

out/_jobs/
  jobs.json                      histórico de jobs da Central de Coletas
  <job>.log                      stdout + stderr do job

out/_runs/<job>/<dataset>/       saída isolada de jobs criados pela interface
```

O recorte de `_filtrados` usa as palavras do termo sem acento e sem preposições: `farmacia` exige “farmacia”, `clinica veterinaria` exige “clinica” e “veterinaria” em nome+categoria; termos com “pizza” usam só “pizza” (pega “Pizza Hut”). Em multi-termo, basta casar um dos termos. O `_resumo.json` traz `filtrados` (contagem) e `filtro` (palavras usadas); coletas de pizzaria mantêm também `pizzarias`. Coletas antigas têm só `_pizzarias.*` e `"pizzarias"`, e continuam legíveis: a interface e a API leem `_lugares_unicos.jsonl`.

Colunas úteis do CSV:

| Coluna | Significado |
|---|---|
| `cidade` | Cidade **buscada** na consulta. |
| `cidade_principal` | Município obtido pelo **endereço**; use esta para contar por município. |
| `consulta` | `0` = principal, `1`/`2` = extras, `tile` = tiling. |
| `dist_centro_km` | Distância até o centro do município. |
| `longe` | `true` quando fica a mais de 30 km do centro. |
| `municipio_confere` | Se o município do endereço confere com o buscado. |
| `telefone`, `whatsapp`, `site` | Contato disponível. |
| `nota`, `avaliacoes` | Reputação no Google Maps. |
| `lat`, `lng` | Coordenadas WGS84. |
| `place_id` | Identidade do lugar (dedupe). |

## Variáveis de ambiente

| Variável | Padrão | Uso |
|---|---|---|
| `MAPS_CHROME` | `C:\Program Files\Google\Chrome\Application\chrome.exe` | Caminho do Chrome. |
| `MAPS_PROFILE` | `C:\chrome-bot-profile` | Perfil dedicado da v1. |
| `MAPS_PORT` | `9222` | Porta CDP da v1. |
| `MAPS_OUT_DIR` | `<repo>/out` | Pasta de datasets lida pela API. |
