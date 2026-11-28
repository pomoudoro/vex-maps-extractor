# Guia do usuário

[← voltar ao README](../README.md)

Este guia mostra **tudo o que dá para escolher** numa coleta, do começo ao fim, pela interface e pela linha de comando. Se você ainda não instalou, siga o [Início rápido](../README.md#início-rápido) (é `instalar.bat` e depois `iniciar.bat`).

Na interface, a aba **Nova pesquisa** é um assistente de 4 etapas, que seguem as perguntas de toda coleta:

![Nova coleta, etapa O que buscar](img/nova-coleta.jpg)


| Etapa | Pergunta | Exemplo |
|---|---|---|
| 1. **O que buscar** | O que você procura? | `pizzaria`, `clínica veterinária, pet shop` |
| 2. **Onde buscar** | Em que lugar? | uma cidade, várias, um estado, vários, o Brasil |
| 3. **Opções** | Algo fora do padrão? | testar com poucas cidades, completar cidades grandes, buscar e-mails |
| 4. **Revisar e iniciar** | Está tudo certo? | resumo, tempo estimado, botão **Iniciar coleta** |

Depois da coleta: filtrar, exportar, buscar e-mails, comparar com a coleta anterior (§6).

---

## 1. O que buscar: o termo

| Opção | Na interface (etapa **O que buscar**) | Na linha de comando |
|---|---|---|
| **Escolher um segmento pronto** (~2.500 em *Profissionais* e *Estabelecimentos*) | Procure pelo nome ou abra uma categoria e clique em **adicionar** | Copie o termo de `lista.json` para `--termo` |
| **Digitar o seu termo** | Campo **Termo de busca** | `--termo "advogado trabalhista"` |
| **Vários termos na mesma coleta** (até 8) | Adicione vários segmentos ou separe por vírgula no campo | `--termo "pizzaria,hamburgueria"` |

Cada termo é buscado em cada cidade escolhida, e o resultado sai num conjunto só, sem repetidos. A busca de segmentos acha o começo das palavras e ignora acentos: `pet` acha *Pet shops*, `clin vet` acha *Clínicas veterinárias*.

**Dicas:**
- Use o nome do **tipo de lugar**, como as pessoas buscam no Maps: `dentista`, não `melhor dentista barato`.
- Termo genérico traz mais coisa (`restaurante`); específico traz menos e mais certeiro (`restaurante japonês`).
- Se um termo sozinho não cobre o segmento, junte sinônimos: `pet shop, agropecuária`.

---

## 2. Onde buscar: o escopo geográfico

| Quero coletar em… | Na interface (etapa **Onde buscar**) | Na linha de comando | Tempo aproximado* |
|---|---|---|---|
| **Uma cidade** | 1 estado → **Adicionar cidade** | `--uf SP --cidades "Campinas"` | ~30 s a ~1 min |
| **Várias cidades do mesmo estado** | 1 estado → adicione as cidades | `--uf SP --cidades "Campinas,Santos,Sorocaba"` | ~1–2 s por cidade |
| **Cidades em estados diferentes** | Marque os estados → adicione as cidades (aparecem como `Nome (UF)`) | `--uf SP,RJ --cidades "Campinas (SP),Niterói (RJ)"` | ~1–2 s por cidade |
| **Um estado inteiro** | 1 estado e **nenhuma** cidade | `--uf SP` | SP (645 cidades): ~17 min |
| **Vários estados** | Marque os estados | `--uf PR,SC,RS` | soma dos estados |
| **Uma região inteira** | Botões **Norte, Nordeste, Sudeste, Sul, Centro-Oeste** | `--uf sul` (ou `norte`, `nordeste`, `sudeste`, `centro-oeste`, `N`, `NE`, `S`, `CO`) | soma dos estados |
| **O Brasil inteiro** | Botão **Brasil inteiro** | `--uf all` | 5.571 cidades: ~2–3 h |
| **Só uma amostra para testar** | **Opções → Testar com poucas cidades** | `--limite 10` | — |
| **Até um horário** (ex.: só 1 hora hoje) | **Opções → Parar depois de N minutos** | `--max-minutos 60` | — |

\* Com o ritmo padrão (2,5 buscas por segundo), um segmento comum. Termos com muitos resultados levam mais. Os números vêm de uma coleta real de `pizzaria` em SP.

**Como as cidades são reconhecidas:** pelo nome, sem precisar de acento ou maiúscula (`sao carlos` acha *São Carlos*). Com mais de um estado marcado, as sugestões mostram `Nome (UF)`; na linha de comando, use o mesmo formato (`--cidades "Campinas (SP)"`) quando o nome existir em mais de um estado.

**Tempo estimado:** a Revisão soma ~30 s de preparo por termo (abrir o Chrome e preparar a busca) a `cidades × 1,6 s × (2,5 / velocidade) × termos`. É uma referência, não uma garantia. A busca de e-mails e o completar cidades grandes vêm depois e levam mais.

**Antes de um estado grande ou do Brasil inteiro**, faça um teste com *Testar com poucas cidades* = 10. Ele confirma em menos de 1 minuto que o Chrome, o termo e a sua conexão estão funcionando.

---

## 3. Profundidade: normal, completa ou detalhada

| Tipo | O que faz | Quando usar | Onde |
|---|---|---|---|
| **Busca completa** (padrão) | Busca cidade por cidade e pagina até acabarem os resultados. Em cidades com menos de 40 resultados, faz **buscas extras** para achar o que faltou | Quase sempre | Interface (padrão) ou `run_parallel.py` |
| **Completar cidades grandes** | Depois da busca principal, divide as cidades com 100+ lugares em pedaços do mapa do IBGE e busca cada um. É o que leva São Paulo de centenas para milhares de lugares | Cidades grandes, quando você quer **tudo** | **Opções → Completar cidades grandes** (1 termo) ou `--tiling` |
| **Busca detalhada** | Abre o Maps e rola a lista, como uma pessoa faria; pode abrir a página de detalhe de cada lugar. Para em ~120 lugares | Uma cidade, quando você quer as páginas de detalhe | **Opções → Opções avançadas → Tipo de busca** ou `main.py` |

**Completar cidades grandes pela interface:** marque a opção. Quando a busca principal termina, uma segunda etapa começa sozinha na mesma coleta; acompanhe as duas no Histórico.

**Pela linha de comando** (rode depois da busca principal, com o mesmo `--out`):

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --tiling
```

O completar cidades grandes não funciona com vários termos na mesma coleta: faça uma coleta por termo.

**Lugares das cidades vizinhas:** os pedaços do mapa na borda da cidade também trazem lugares dos municípios ao redor. Num teste real em Campinas (`pet shop`), a busca completa trouxe 243 pet shops de Campinas, e completando as cidades grandes foram 542 de Campinas mais 567 de Hortolândia, Sumaré, Valinhos e outras vizinhas. Para ficar só com a cidade, use o filtro **Municípios** no Explorar.

---

## 4. Opções (etapa **Opções**)

Tudo já vem no padrão recomendado. **Se não tiver certeza, não mude nada.**

| Opção | Padrão | O que muda |
|---|---|---|
| **Testar com poucas cidades** | todas | Coleta só as primeiras N cidades. Para testes ou coletas parciais. |
| **Parar depois de N minutos** | sem limite | Para de começar cidades novas depois desse tempo. Continue depois pelo Histórico. |
| **Completar cidades grandes** | desligado | Ver §3. Só com um termo. |
| **Buscar e-mails e redes sociais ao terminar** | desligado | Ao terminar, visita os sites e busca e-mail e redes sociais (ver §6). |
| **Avisar o que mudou desde uma coleta anterior** | não comparar | Ao terminar, compara com a coleta escolhida e mostra quantos lugares são novos ou sumiram (ver §6). |

### Opções avançadas (recolhidas)

| Grupo | Opção | Padrão | Linha de comando |
|---|---|---|---|
| Tipo de busca | Busca completa / Busca detalhada | completa | `run_parallel.py` / `main.py` |
| Ritmo | **Velocidade** (buscas por segundo) | 2,5 | `--rate` |
| Ritmo | **Buscas simultâneas** | 4 | `--concurrency` |
| Ritmo | **Navegadores ao mesmo tempo** (só ajuda com mais de uma conexão de internet) | 1 | `--workers` |
| Ritmo | **Parar depois de N cidades seguidas com erro** (0 desliga) | 10 | `--max-erros-seguidos` |
| Busca | **Buscas extras em cidades pequenas** | padrão do termo | `--extras` |
| Busca | **Coletar de novo as cidades já feitas** | desligado | `--refazer` |
| Cidades grandes | Entrar a partir de N lugares | 100 | `--tiling-min` |
| Cidades grandes | Tamanho inicial do pedaço (km) | 12 | `--tile-km` |
| Cidades grandes | Menor pedaço (km) | 1,5 | `--tile-min-km` |
| Cidades grandes | Dividir com N lugares | 100 | `--tile-split` |
| Cidades grandes | Máximo de buscas por cidade | 1500 | `--tiling-max-req` |
| Cidades grandes | Reabrir pedaços que ficaram cheios | desligado | `--tiling-reabrir` |
| Navegador | Caminho do navegador (`chrome.exe`, `msedge.exe`, `brave.exe` ou `chromium.exe`) | Chrome instalado | `--chrome` |
| Navegador | Manter o navegador aberto no fim | desligado | `--manter-chrome` |

Na busca detalhada os campos são outros: **Rolagens da lista** (0 = até o fim), **Páginas de detalhe a abrir** e **Rápida, sem páginas de detalhe**. O botão **Voltar tudo ao padrão** desfaz as opções avançadas.

Ficam só na linha de comando, de propósito, por serem detalhes internos: `--seed-cidade`, `--lease`, `--template-refresh-*`, `--profile-base`, `--port-base` e o `batch.py` (busca detalhada em várias cidades).

---

## 5. Durante a coleta

- Na etapa **Revisar e iniciar**, clique em **Iniciar coleta**. O andamento e o registro aparecem em tempo real; **Cancelar** para a qualquer momento.
- Uma coleta roda por vez. Se você iniciar outra, ela espera na fila. O **Histórico** mostra todas.
- **Bloqueio do Google** (código 42): a coleta para sozinha e guarda o que já fez, inclusive as cidades que estavam no meio. Espere algumas horas e use **Continuar**, de preferência com uma *Velocidade* menor.
- **Muitos erros seguidos** (código 43): 10 cidades seguidas falharam (Chrome fechado, internet caiu). A coleta para em vez de insistir; o progresso fica salvo. Resolva a causa e use **Continuar**.
- **Retomar de onde parou:**
  - Na interface, use **Continuar** no **Histórico** em coletas que falharam, foram canceladas ou interrompidas. Ela continua na mesma coleta, com os mesmos parâmetros.
  - Pela linha de comando, rode **o mesmo comando** com o mesmo `--out` que ele continua. Isso vale também para uma coleta que a interface começou: use `--out out/_runs/<id>` com o mesmo estado e o mesmo termo.

### O Histórico

Cada coleta mostra o termo, o tipo, onde foi buscado, a data, o total de lugares e:

| Botão | O que faz |
|---|---|
| **Abrir resultados** | Abre a coleta em Explorar empresas |
| **Continuar** | Retoma uma coleta que parou no meio |
| **Repetir esta coleta** | Abre a Nova pesquisa já preenchida, comparando com esta coleta. É o caminho para quem coleta todo mês |
| **Verificar** | Confere a coleta (ver §6) |
| **Ver registro** / **Acompanhar** | O registro do que aconteceu |

---

## 6. Depois da coleta

### Explorar e filtrar (aba **Explorar empresas**)

Escolha a coleta no seletor do topo: ela aparece pelo nome (*termo · estado · cidades · data*), e dá para procurar por qualquer um desses. Dá para combinar:

- **Busca** por nome, endereço, bairro ou categoria.
- **Categoria, município, bairro** (vários de cada) e **estado**.
- **Presença de dados:** tem / não tem site, telefone, WhatsApp.
- **Contatos dos sites** (depois de buscar e-mails): tem e-mail, tem rede social, situação do site (ativo, parado, erro), qualidade do contato mínima.
- **Nota** do Google (de/até, atalho ≥ 4,5) e **número de avaliações**.
- **Ordenar** por relevância, nome, nota, avaliações, endereço, cidade, distância ou qualidade do contato.
- **Mapa** junto com a lista. **Listar só o que está no mapa** limita a lista à parte do mapa na tela. Lugares sem localização (por exemplo, empresas que atendem sem endereço) aparecem só na lista.

A URL guarda todos os filtros: copie e mande para alguém, ou salve nos favoritos.

### Exportar

**Exportar** baixa **exatamente o que está filtrado** (o menu diz quantos lugares) em **Excel**, **CSV**, **GeoJSON** (para programas de mapa) ou **JSONL** (para quem programa). Em **Escolher as colunas…** você escolhe quais campos saem e em que ordem: nome, categoria, telefone, WhatsApp, site, endereço, bairro, cidade, UF, nota, avaliações, e-mail, Instagram, Facebook, LinkedIn, situação do site, qualidade do contato, coordenadas, link do Maps.

### Buscar e-mails e redes sociais

O Google Maps não traz e-mail. A busca de e-mails visita o **site** de cada empresa e procura e-mail, telefone, WhatsApp, Instagram, Facebook e LinkedIn. Use **Buscar e-mails** acima da lista (ou marque a opção na Nova pesquisa) e escolha de quais lugares:

| Opção | Quando usar |
|---|---|
| **Só os N lugares filtrados agora** (aparece quando há filtro) | Você só quer os e-mails de quem está na lista agora |
| **Todos os lugares da coleta** | Primeira vez, coleta inteira |
| **Só quem ainda não tem e-mail** | Completar uma rodada anterior |
| **Só os desatualizados** | Atualizar uma base antiga (passou da validade, padrão 90 dias) |

![Buscar e-mails só dos lugares filtrados](img/buscar-emails.jpg)

O diálogo mostra quantos sites serão visitados e quanto tempo deve levar. Em **Opções avançadas**: sites ao mesmo tempo, máximo de sites (0 = todos), validade da busca em dias e páginas por site. Os dados da coleta nunca mudam; os contatos ficam num arquivo à parte. Linha de comando: `python -m maps_v2.enrich --out <pasta>` (ver [CLI](CLI.md#enriquecimento-de-contatos)).

### Verificar uma coleta

No seletor de coleta do topo (**Verificar esta coleta**) ou no Histórico (**Verificar**). Mostra, em linguagem simples, se todas as cidades foram coletadas, se alguma deu erro ou bloqueio, se o resultado está em dia, quantas buscas falharam e quanto dos lugares tem telefone, site, nota e localização. Não altera nada. Linha de comando: `verify.py --out <pasta>` (auditoria completa, que também reconsolida).

### Comparar e juntar coletas (aba **Comparar**)

- **Comparar:** escolha duas coletas para ver o que é **novo** (abriu ou passou a aparecer), **removido** e **alterado** (telefone, site, nota…).
- **Combinar:** junta coletas numa só, sem repetidos. Se o mesmo lugar estiver nas duas, fica a versão **mais completa** ou a da **coleta mais nova**.
- **Alerta automático:** na Nova pesquisa, **Opções → Avisar o que mudou desde uma coleta anterior** (ou **Repetir esta coleta** no Histórico, que já vem com isso marcado). Ao terminar, a coleta nova mostra quantos lugares são novos ou sumiram. Linha de comando: `--baseline <pasta-da-coleta-anterior>`.

---

## 7. Receitas prontas

**"Quero as clínicas veterinárias de Campinas que têm WhatsApp, numa planilha."**
Nova pesquisa → *O que buscar:* `clínica veterinária` → *Onde buscar:* SP → adicionar *Campinas* → Revisar → **Iniciar coleta** → Explorar → WhatsApp: **Com** → Exportar → Excel.

**"Quero prospectar 3 segmentos em toda a Região Sul, com e-mail."**
Nova pesquisa → `contabilidade, advocacia, imobiliária` → botão **Sul** → *Opções:* marque **Buscar e-mails e redes sociais ao terminar** → Iniciar. Depois: Explorar → Com e-mail: **Com** → Exportar → Escolher as colunas: Nome, E-mail principal, Telefone, Cidade.

**"Quero os e-mails só das empresas com nota alta que já coletei."**
Explorar → Nota ≥ 4,5 → **Buscar e-mails** → **Só os N lugares filtrados agora**.

**"Quero todas as academias da cidade de São Paulo, sem deixar nada de fora."**
Nova pesquisa → `academia` → SP → adicionar *São Paulo* → *Opções:* **Completar cidades grandes** → Iniciar. Pela linha de comando, os dois passos são:

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo academia --cidades "Sao Paulo" --out out/SP-academia
```

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo academia --cidades "Sao Paulo" --out out/SP-academia --tiling
```

**"Quero saber todo mês quais pizzarias abriram ou fecharam em SP."**
Colete uma vez. No mês seguinte, abra o **Histórico** → **Repetir esta coleta** → Iniciar. Ao terminar, a coleta nova avisa o que mudou; para ver lugar por lugar, use **Comparar**.

**"Quero o Brasil inteiro."**
Primeiro um teste: **Brasil inteiro** com *Testar com poucas cidades* = 10. Depois sem limite, com tempo: são ~2–3 h no ritmo padrão. Se precisar parar, use **Parar depois de N minutos** e continue depois pelo **Histórico → Continuar**.

---

## 8. Checklist antes de iniciar

- [ ] **Termo:** é o nome do tipo de lugar, como alguém buscaria no Maps?
- [ ] **Vários termos?** Até 8, separados por vírgula.
- [ ] **Onde:** uma cidade / várias / um estado / vários / uma região / o Brasil.
- [ ] **Teste primeiro:** *Testar com poucas cidades* = 10 antes de um estado grande ou do Brasil.
- [ ] **Cidades grandes a fundo?** Marque *Completar cidades grandes* (um termo).
- [ ] **Precisa de e-mail?** Marque *Buscar e-mails e redes sociais ao terminar*, ou busque depois só dos filtrados.
- [ ] **Coleta repetida?** Use *Repetir esta coleta* no Histórico para já sair com o aviso do que mudou.
- [ ] **Opções avançadas no padrão.** Só mude a *Velocidade* se foi bloqueado (baixe para 1,5).
- [ ] **Deixe o computador ligado** e a janela do `iniciar.bat` aberta até terminar.

## 9. Tudo o que dá para fazer, num só lugar

| Possibilidade | Interface | Linha de comando |
|---|:---:|:---:|
| Termo do catálogo / digitado | ✅ | ✅ |
| Até 8 termos na mesma coleta | ✅ | ✅ |
| Uma cidade / várias / de estados diferentes | ✅ | ✅ |
| Estado inteiro / vários / região / Brasil inteiro | ✅ | ✅ |
| Amostra (limite de cidades) / janela de tempo | ✅ | ✅ |
| Completar cidades grandes (tiling) e seus ajustes | ✅ (1 termo) | ✅ |
| Busca detalhada (uma cidade) | ✅ (avançado) | ✅ (`main.py`) |
| Busca detalhada em várias cidades | — | ✅ (`batch.py`) |
| Velocidade, buscas simultâneas, navegadores, parada por erros | ✅ (avançado) | ✅ |
| Navegador alternativo (Edge, Brave, Chromium) | ✅ (avançado) | ✅ (`--chrome`) |
| Retomar uma coleta interrompida | ✅ (Histórico → Continuar) | ✅ |
| Repetir uma coleta | ✅ (Histórico) | ✅ (mesmo comando, `--out` novo) |
| Refazer cidades | ✅ (avançado) | ✅ |
| Filtrar, ordenar, mapa | ✅ | — |
| Exportar Excel / CSV / JSONL / GeoJSON com colunas escolhidas | ✅ | CSV/JSONL gerados na pasta |
| Buscar e-mails e redes (todos, sem e-mail, desatualizados) | ✅ | ✅ |
| Buscar e-mails só dos lugares filtrados | ✅ | ✅ (`--place-ids-arquivo`) |
| Validade da busca e páginas por site | ✅ (avançado) | ✅ |
| Comparar duas coletas | ✅ | ✅ (`diff.py`) |
| Combinar coletas | ✅ | ✅ (`merge.py`) |
| Alerta automático contra a coleta anterior | ✅ | ✅ (`--baseline`) |
| Verificar a coleta | ✅ (só leitura) | ✅ (`verify.py`, completa) |
