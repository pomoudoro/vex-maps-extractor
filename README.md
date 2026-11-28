# VEX Maps Extractor

[![CI](https://github.com/pomoudoro/vex-maps-extractor/actions/workflows/ci.yml/badge.svg)](https://github.com/pomoudoro/vex-maps-extractor/actions/workflows/ci.yml)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)](LICENSE)

**Colete todas as empresas de um segmento em um estado inteiro do Google Maps (todas as cidades, não só as 120 primeiras de cada busca) e explore o resultado num mapa com filtros, no seu computador.**

![Explorar empresas: lista de pet shops de Campinas ao lado do mapa com os agrupamentos de pontos](docs/img/explorar.jpg)

> *English:* VEX Maps Extractor collects Google Maps business listings across every municipality of a Brazilian state, paginates the Maps JSON endpoint instead of scrolling the list, splits dense cities with a quadtree over IBGE boundaries, and ships a local web UI to explore, filter and export the results. Windows-first.

---

## O que ele faz

- **Varre um estado inteiro de uma vez.** Ex.: `pizzaria` em todos os 645 municípios de SP, ou em várias UFs, com até 8 termos na mesma coleta.
- **Não para nos ~120 resultados da lista do Maps.** Cidades grandes são divididas em quadrados menores até esgotar os resultados.
- **Interface local com mapa e filtros**: categoria, município, bairro, nota, avaliações, quem tem site/telefone/WhatsApp. Exporta para **Excel, CSV, JSONL ou GeoJSON**, com as colunas que você escolher.
- **Cuida dos dados depois da coleta**: compara duas coletas (o que abriu e o que fechou), junta coletas, avisa quando algo mudou e busca **e-mail e redes sociais** nos sites das empresas.

## Por que usar o VEX e não outro scraper open source?

A maioria dos scrapers de Google Maps abre a busca e **rola a lista lateral** coletando o que aparece. Funciona para uma busca pequena, mas o Maps corta essa lista por volta de **120 lugares**. Numa cidade como São Paulo, você fica com a ponta do iceberg.

| | Scraper que rola a lista do Maps | **VEX Maps Extractor** |
|---|---|---|
| **Resultados por busca** | Para por volta de 120 | Pagina o endpoint JSON do Maps até acabarem os resultados |
| **Cidades grandes** | Só o topo da lista | Cobre o mapa do município (malha do IBGE) com quadrados que se subdividem onde há muitos lugares |
| **Abrangência** | Uma busca por vez, cidades digitadas à mão | Todos os municípios de uma ou mais UFs, com vários termos, num comando só |
| **Se cair no meio** | Geralmente recomeça | Checkpoint em SQLite: Ctrl+C, queda de luz ou bloqueio, rode de novo e ele continua de onde parou |
| **Bloqueio do Google** | Navegador automatizado, ritmo solto | Usa o **seu Chrome** via CDP, com limite global de requisições por segundo, e para sozinho ao detectar bloqueio sem perder o progresso |
| **Feito para o Brasil** | Genérico | Municípios do IBGE, município corrigido pelo endereço, WhatsApp separado do telefone |
| **Depois da coleta** | Um CSV | Interface com mapa, filtros, exportação, diff, merge, alertas e enriquecimento de contatos |

**Em números** (SP, termo `pizzaria`, execuções reais do projeto):

| Abordagem | Lugares únicos | Pizzarias | Tempo |
|---|---:|---:|---:|
| Rolando a lista (motor v1 deste projeto) | 9.705 | 6.961 | ~3h53 |
| **VEX (endpoint + quadrados)** | **33.625** | **23.957** | **~30–45 min** |

Só na cidade de São Paulo, a coleta foi de **~39 para ~7.300 lugares**. O ranking do Maps muda entre sessões, então uma nova execução pode variar ~3%.

**Exemplo real numa cidade** (Campinas, termo `pet shop`, 28/11/2026, os três modos com minutos de diferença):

| Modo | Pet shops em Campinas* | Tempo | Buscas no Google |
|---|---:|---:|---:|
| Rolando a lista (busca detalhada) | 107 | ~1,5 min | 6 lotes de rolagem |
| Busca completa | 243 (**2,3×**) | ~30 s | 14 |
| Busca completa + completar cidades grandes | **542 (5×)** | +~2 min | +156 |

\* Lugares com endereço em Campinas e "pet" no nome ou na categoria. Completando as cidades grandes, a coleta também trouxe 567 lugares das cidades vizinhas (Hortolândia, Sumaré, Valinhos…), separáveis pelo filtro de município. A busca completa achou todos os 114 lugares da busca detalhada. Zero erros e nenhum bloqueio no ritmo de 1,5 busca por segundo. Detalhes em [docs/historico/teste-real-2026-11-28.md](docs/historico/teste-real-2026-11-28.md).

**Quando não é para você:** se você precisa de dados fora do Brasil, roda Linux/macOS (o projeto é Windows-first e não foi testado neles) ou quer um serviço na nuvem com API pronta.

---

## Início rápido

**1. Instale os pré-requisitos** (se ainda não tiver). No PowerShell:

```powershell
winget install Python.Python.3.13
```

```powershell
winget install OpenJS.NodeJS.LTS
```

```powershell
winget install Google.Chrome
```

**2. Baixe o projeto.** Baixe o ZIP da [versão mais recente](https://github.com/pomoudoro/vex-maps-extractor/releases/latest) (em *Assets*, **Source code (zip)**) e extraia, ou:

```powershell
git clone https://github.com/pomoudoro/vex-maps-extractor.git
```

Os próximos passos são dentro da pasta criada (`vex-maps-extractor`, ou a que o ZIP extraiu, como `vex-maps-extractor-1.0.0`).

**3. Dê dois cliques em `instalar.bat`.** Ele confere o que está instalado, prepara tudo e diz o que falta, se faltar algo. Leva ~1 minuto na primeira vez e pode ser rodado de novo sem problema.

**4. Dê dois cliques em `iniciar.bat`.** O navegador abre a interface em `http://127.0.0.1:8000`. Deixe a janela preta aberta enquanto usa; feche-a para desligar.

**5. Faça sua primeira coleta:** aba **Nova pesquisa** → *O que buscar* (ex.: *Pizzarias*) → *Onde buscar* (o estado) → **Iniciar coleta**. Quando terminar, o resultado aparece em **Explorar empresas**. Para ver todas as opções, leia o [Guia do usuário](docs/GUIA_DO_USUARIO.md).

> **Dica:** antes de um estado grande, teste com poucas cidades (*Opções → Testar com poucas cidades*). Na primeira vez o Chrome pode pedir para aceitar cookies; aceite uma vez e ele lembra.

---

## Como usar a interface

**Explorar empresas**
1. Escolha a coleta no seletor do topo.
2. Busque por nome, endereço, bairro ou categoria.
3. Combine filtros: categoria, município, nota, avaliações, quem tem site/telefone/WhatsApp/e-mail.
4. Veja na lista e no mapa; clique num lugar para ver os detalhes e abrir no Google Maps.
5. **Exportar** baixa o resultado filtrado em Excel, CSV, JSONL ou GeoJSON, com as colunas que você escolher. A URL guarda os filtros: copie para compartilhar.

**Nova pesquisa**: assistente em 4 etapas (*O que buscar → Onde buscar → Opções → Revisar e iniciar*), com tudo no padrão recomendado e as opções avançadas recolhidas. Uma coleta por vez; as seguintes entram na fila. No **Histórico**, cada coleta tem **Abrir resultados**, **Continuar**, **Repetir esta coleta** (já comparando com a anterior) e **Verificar**.

**Buscar e-mails**: visita o site de cada empresa, da coleta inteira ou só dos lugares filtrados, e mostra antes quanto tempo vai levar.

**Comparar**: escolha duas coletas para ver o que abriu, fechou ou mudou, ou junte várias em uma.

A interface segue o tema claro ou escuro do sistema.

Os resultados ficam na pasta `out/` do projeto.

### Como ela é

| | |
|---|---|
| ![Nova coleta: escolha do segmento pronto "Pet shops"](docs/img/nova-coleta.jpg) | ![Revisar e iniciar: resumo da coleta com alerta contra a anterior e tempo estimado](docs/img/revisar.jpg) |
| **Nova coleta:** segmentos prontos ou o seu termo | **Revisar e iniciar:** resumo, alerta e tempo estimado |
| ![Detalhe de um lugar com e-mail, site e telefone](docs/img/detalhe.jpg) | ![Buscar e-mails só dos 8 lugares filtrados, com prévia de sites e tempo](docs/img/buscar-emails.jpg) |
| **Detalhe:** contatos do site e link para o Maps | **Buscar e-mails:** da coleta inteira ou só dos filtrados |
| ![Comparar: busca detalhada x busca completa, 1.082 lugares novos](docs/img/comparar.jpg) | ![Histórico com abrir resultados, repetir, verificar](docs/img/historico.jpg) |
| **Comparar:** o que é novo, sumiu ou mudou | **Histórico:** abrir, continuar, repetir e verificar |
| ![Verificar coleta: tudo certo, 1.196 lugares](docs/img/verificar.jpg) | ![Explorar no tema escuro](docs/img/explorar-escuro.jpg) |
| **Verificar:** a coleta conferida em linguagem simples | **Tema escuro**, seguindo o sistema |

<p>
  <img src="docs/img/celular-lista.jpg" alt="Lista no celular" width="220">
  <img src="docs/img/celular-mapa.jpg" alt="Mapa no celular" width="220">
</p>

**Uma cidade, várias, um estado, vários ou o Brasil inteiro?** O **[Guia do usuário](docs/GUIA_DO_USUARIO.md)** mostra todas as escolhas possíveis, receitas prontas e um checklist antes de iniciar.

---

## Pela linha de comando

Tudo que a interface faz também roda no terminal. Os dois comandos mais usados:

```powershell
# teste rápido em 4 cidades
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --cidades "Campinas,Santos,Sao Carlos,Pederneiras" --out out/canario-SP-pizzaria
```

```powershell
# estado inteiro (rode de novo com --tiling depois para as cidades grandes)
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2
```

Referência completa (tiling, retomar, auditoria, enriquecimento, diff, merge, todos os parâmetros e arquivos gerados): **[docs/CLI.md](docs/CLI.md)**. Há scripts comentados em [`exemplos/`](exemplos/README.md).

---

## Problemas comuns

<details>
<summary><b>O Windows bloqueou o <code>instalar.bat</code> ("O Windows protegeu o computador")</b></summary>

Clique em **Mais informações → Executar assim mesmo**. Se você baixou o ZIP, também dá para clicar com o botão direito no ZIP → **Propriedades → Desbloquear** antes de extrair.
</details>

<details>
<summary><b>"Python 3.12 ou mais novo não foi encontrado" / "Node.js não foi encontrado" / "Node.js … é antigo demais"</b></summary>

Instale com os comandos `winget` do [Início rápido](#início-rápido), **feche e abra** o terminal (ou o Explorer) e rode `instalar.bat` de novo. A interface precisa do Node **20.19+ ou 22.12+** (o Node 21 e o 22.0–22.11 não servem); o `winget install OpenJS.NodeJS.LTS` instala uma versão que serve, inclusive por cima de uma antiga.
</details>

<details>
<summary><b>A porta 8000 já está em uso</b></summary>

O `iniciar.bat` usa a próxima porta livre sozinho e mostra o endereço na janela. Se o VEX já estiver rodando, ele só abre o navegador.
</details>

<details>
<summary><b>A coleta parou com "bloqueio" ou código 42</b></summary>

O Google limitou o seu IP. Nada foi perdido: espere algumas horas e use **Continuar** no **Histórico**, que ela segue de onde parou. Se acontecer sempre, diminua a **Velocidade** em *Opções → Opções avançadas* (padrão 2,5 buscas por segundo; tente 1,5). Pelo terminal, rode o mesmo comando com `--rate 1.5`.
</details>

<details>
<summary><b>A coleta parou com "várias cidades seguidas com erro" (código 43)</b></summary>

Dez cidades seguidas falharam, quase sempre porque o Chrome foi fechado ou a internet caiu. A coleta para em vez de insistir, e o progresso fica salvo. Resolva a causa e use **Continuar** no **Histórico**.
</details>

<details>
<summary><b>Como atualizar para uma versão nova?</b></summary>

Com git: `git pull` e rode `instalar.bat`; suas coletas em `out/` são mantidas. Com ZIP: extraia a versão nova, copie para ela a sua pasta `out/` e rode `instalar.bat`.
</details>

---

## Requisitos

| Item | Para quê |
|---|---|
| Windows 10 ou 11 | O projeto usa o Chrome e os caminhos do Windows. |
| Google Chrome | A coleta roda dentro do seu Chrome (não precisa de `playwright install`). |
| Python 3.12+ | Motor de coleta e API. |
| Node.js 20.19+ ou 22.12+ | Só para montar a interface na instalação (exigência do Vite 7). |
| Internet | Google Maps e, na instalação, os dados de municípios do IBGE. |

---

## Uso responsável

- **O Google limita por IP.** Mantenha o ritmo padrão e teste com poucas cidades antes de um estado inteiro.
- **Termos de Serviço e LGPD.** Os dados vêm de páginas públicas do Google Maps; o uso é responsabilidade de quem executa. Respeite os Termos de Serviço do Google e a LGPD ao armazenar e compartilhar dados de empresas e pessoas.
- **Sem autenticação.** A interface foi feita para uso local (`127.0.0.1`). Não exponha na rede sem um proxy com autenticação na frente.

Outras limitações conhecidas (uma coleta por vez, logs sem rotação, processo órfão após reinício) estão em [docs/ARQUITETURA.md](docs/ARQUITETURA.md).

---

## Documentação

| Documento | Conteúdo |
|---|---|
| [docs/GUIA_DO_USUARIO.md](docs/GUIA_DO_USUARIO.md) | Todas as escolhas de uma coleta, receitas e checklist |
| [docs/CLI.md](docs/CLI.md) | Todos os comandos, parâmetros e arquivos gerados |
| [docs/ARQUITETURA.md](docs/ARQUITETURA.md) | Como funciona por dentro e estrutura do repositório |
| [docs/API.md](docs/API.md) | Endpoints HTTP da API local |
| [docs/DESENVOLVIMENTO.md](docs/DESENVOLVIMENTO.md) | Ambiente de dev, testes e CI |
| [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md) | Contrato de dados da API |
| [docs/JOBS_API.md](docs/JOBS_API.md) · [docs/JOBS_ARCHITECTURE.md](docs/JOBS_ARCHITECTURE.md) | Jobs de coleta |
| [exemplos/](exemplos/README.md) | Scripts prontos: canário, UF completa, retomada, multiworker, tiling |
| [docs/historico/](docs/historico/) | Relatórios: [teste real em Campinas](docs/historico/teste-real-2026-11-28.md), [avaliação de UX](docs/historico/avaliacao-ux-2026-11-27.md) |

## Contribuir

Encontrou um problema ou tem uma ideia? Abra uma *issue* descrevendo o que fez, o que esperava e o que aconteceu (sem colar dados de empresas ou pessoas). Para mexer no código, veja [docs/DESENVOLVIMENTO.md](docs/DESENVOLVIMENTO.md): os testes rodam com `pytest` e `npm test`, nunca acessam o Google, e o CI confere tudo, inclusive a instalação do zero, a cada envio.

## Licença

Código sob [MIT](LICENSE). Copyright (c) 2026 pomoudoro.

Projeto independente, sem vínculo com o Google. "Google Maps" é marca do Google LLC.

Os dados coletados pertencem aos seus titulares e estão sujeitos aos Termos de Serviço do Google Maps e à LGPD. O software é fornecido "como está", sem garantias; os autores não se responsabilizam pelo uso indevido dos dados nem por bloqueios de conta ou IP.
