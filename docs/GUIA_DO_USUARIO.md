# Guia do usuário

[← voltar ao README](../README.md)

Este guia mostra **tudo o que dá para escolher** numa coleta, do começo ao fim, pela interface e pela linha de comando. Se você ainda não instalou, siga o [Início rápido](../README.md#início-rápido) (é `instalar.bat` e depois `iniciar.bat`).

Toda coleta responde a quatro perguntas:

| | Pergunta | Exemplo |
|---|---|---|
| 1 | **O quê** você procura? | `pizzaria`, `clínica veterinária, pet shop` |
| 2 | **Onde?** | uma cidade, várias, um estado, vários, o Brasil |
| 3 | **Com que profundidade?** | rápida, normal ou completa (cidades grandes a fundo) |
| 4 | **O que fazer depois?** | filtrar, exportar, buscar e-mails, comparar com a coleta anterior |

---

## 1. O quê: o termo de busca

| Opção | Na interface | Na linha de comando |
|---|---|---|
| **Escolher do catálogo** (~2.900 segmentos em *Profissionais* e *Estabelecimentos*) | Etapa **Descoberta**: busque ou navegue pelos grupos e clique | Copie o termo de `lista.json` para `--termo` |
| **Digitar o seu termo** | **Descoberta → Definir termo manualmente**, ou etapa **Pesquisa** | `--termo "advogado trabalhista"` |
| **Vários termos na mesma coleta** (até 8) | Etapa **Pesquisa**, separados por vírgula (só motor V2) | `--termo "pizzaria,hamburgueria"` |

Cada termo é buscado em cada cidade escolhida, e o resultado sai num conjunto só, sem repetidos.

**Dicas:**
- Use o nome do **tipo de lugar**, como as pessoas buscam no Maps: `dentista`, não `melhor dentista barato`.
- Termo genérico traz mais coisa (`restaurante`); específico traz menos e mais certeiro (`restaurante japonês`).
- Se um termo sozinho não cobre o segmento, junte sinônimos: `pet shop, agropecuária`.

---

## 2. Onde: o escopo geográfico

| Quero coletar em… | Na interface (etapa **Localização**) | Na linha de comando | Tempo aproximado* |
|---|---|---|---|
| **Uma cidade** | Motor V2 → 1 UF → adicione 1 município | `--uf SP --cidades "Campinas"` | segundos a ~1 min |
| **Várias cidades do mesmo estado** | Motor V2 → 1 UF → adicione os municípios | `--uf SP --cidades "Campinas,Santos,Sorocaba"` | ~1–2 s por cidade |
| **Cidades em estados diferentes** | Motor V2 → selecione as UFs → adicione os municípios (homônimos aparecem como `Nome (UF)`) | `--uf SP,RJ --cidades "Campinas (SP),Niterói (RJ)"` | ~1–2 s por cidade |
| **Um estado inteiro** | 1 UF e **nenhum** município | `--uf SP` | SP (645 cidades): ~17 min |
| **Vários estados** (ex.: Região Sul) | Selecione as UFs (ex.: PR, SC, RS) ou use os botões de região | `--uf PR,SC,RS` | soma dos estados |
| **Uma região inteira** | Botões **Norte, Nordeste, Sudeste, Sul, Centro-Oeste** | `--uf sul` (ou `norte`, `nordeste`, `sudeste`, `centro-oeste`, `N`, `NE`, `S`, `CO`) | soma dos estados |
| **O Brasil inteiro** | Botão **Todos os 27** | `--uf all` | 5.571 cidades: ~2–3 h |
| **Só uma amostra para testar** | **Configurações → Limite de municípios** | `--limite 10` | — |
| **Até um horário** (ex.: só 1 hora hoje) | **Configurações → Máx. minutos** | `--max-minutos 60` | — |

\* Com o ritmo padrão (2,5 requisições/s), um segmento comum. Termos com muitos resultados levam mais. Os números vêm de uma coleta real de `pizzaria` em SP.

**Como as cidades são reconhecidas:** pelo nome, sem precisar de acento ou maiúscula (`sao carlos` acha *São Carlos*). Com mais de uma UF selecionada, as sugestões da interface mostram `Nome (UF)`; na linha de comando, use o mesmo formato (`--cidades "Campinas (SP)"`) quando o nome existir em mais de um estado. Sem a qualificação, o CLI aborta e lista os homônimos qualificados.

**Estimativa na Revisão:** a interface mostra uma duração aproximada calculada por `municípios × 1,6 s × (2,5 / rate) × termos` (rate padrão 2,5). É só uma referência, não uma garantia.

**Antes de um estado grande ou do Brasil inteiro**, faça um teste com *Limite de municípios* = 10. Ele confirma que o Chrome, o termo e a sua conexão estão funcionando em menos de 1 minuto.

---

## 3. Profundidade: rápida, normal ou completa

| Modo | O que faz | Quando usar | Onde |
|---|---|---|---|
| **Motor V1** (cidade única) | Abre o Maps e rola a lista, como uma pessoa faria; pode abrir a página de detalhe de cada lugar | Uma cidade, quando você quer os detalhes de cada página | Interface (**Motor → V1**) ou `main.py` |
| **Motor V2** (padrão) | Consulta o endpoint do Maps cidade por cidade e pagina até o fim. Em cidades com menos de 40 resultados, faz **consultas extras** para achar o que faltou | Quase sempre | Interface (**Motor → V2**) ou `run_parallel.py` |
| **V2 + tiling** (completa) | Depois da varredura, divide as cidades com 100+ lugares em quadrados do mapa do IBGE e busca cada um. É o que leva São Paulo de centenas para milhares de lugares | Cidades grandes, quando você quer **tudo** | Interface (**Completar cidades grandes (tiling)**, V2, 1 termo) ou `--tiling` |

O motor V1 para por volta de 120 lugares por busca. Para mais de uma cidade ou para cidades grandes, use o V2.

**Tiling pela interface:** marque **Completar cidades grandes (tiling)** nas
Configurações. Ao concluir a varredura, o servidor cria automaticamente um
segundo job de tiling no mesmo `out`; acompanhe os dois no Histórico/Execução.

**Tiling pela linha de comando** (rode depois da varredura, com o mesmo `--out`):

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --tiling
```

O tiling não funciona com vários termos na mesma coleta: faça uma coleta por termo.

---

## 4. Configurações (etapa **Configurações**)

Se não tiver certeza, **deixe tudo no padrão**.

| Campo | Padrão | O que muda |
|---|---|---|
| **Rate** (requisições/s) | 2,5 | O ritmo real da coleta. Mais alto = mais rápido e mais chance de bloqueio. Se foi bloqueado, baixe para 1,5. |
| **Concorrência** | 4 | Buscas simultâneas. Quem limita de verdade é o *Rate*. |
| **Workers** | 1 | Quantos Chromes. Só ajuda se você tiver mais de um IP/proxy. |
| **Limite de municípios** | todos | Para testes ou coletas parciais. |
| **Máx. minutos** | sem limite | Para de pegar cidades novas depois de N minutos. |
| **Consultas extras** | padrão | Buscas adicionais em cidades com poucos resultados. Deixe vazio para usar o padrão. |
| **Refazer municípios já coletados** | desligado | Ignora o que já foi coletado e busca de novo. |
| **Enriquecer contatos automaticamente ao concluir** | desligado | Ao terminar, visita os sites e busca e-mail e redes sociais (ver §6). |

No motor V1 os campos são outros: **Scrolls** (0 = rolar até o fim), **Detalhes** (quantas páginas de detalhe abrir) e **Coleta rápida** (sem detalhes).

---

## 5. Durante a coleta

- Em **Revisão & Execução**, clique em **Iniciar Coleta**. O progresso e o log aparecem em tempo real; **Cancelar** para a qualquer momento.
- Uma coleta roda por vez. Se você iniciar outra, ela espera na fila. O **Histórico** mostra as anteriores.
- **Bloqueio do Google** (código 42): a coleta para sozinha e guarda o que já fez, inclusive as cidades que estavam no meio. Espere algumas horas e use **Continuar**, de preferência com um *Rate* menor.
- **Muitos erros seguidos** (código 43): 10 cidades seguidas falharam (Chrome fechado, internet caiu). A coleta para em vez de insistir; o progresso fica salvo. Resolva a causa e use **Continuar**.
- **Retomar de onde parou:**
  - Na interface, use **Continuar** no **Histórico** para jobs V2 `falhou`, `cancelada`, `interrompida` ou `desconhecido`. O servidor cria um novo job no mesmo `out`, com os mesmos parâmetros.
  - Pela linha de comando, rode **o mesmo comando** com o mesmo `--out` que ele continua. Isso vale também para uma coleta que a interface começou: use `--out out/_runs/<id>` com a mesma UF e o mesmo termo.

---

## 6. Depois da coleta

### Explorar e filtrar (aba **Explorar empresas**)

Escolha a coleta no seletor do topo. Dá para combinar:

- **Busca livre** por nome, endereço, bairro ou categoria.
- **Categoria, município, bairro** (multisseleção) e **estado**.
- **Presença de dados:** tem / não tem site, telefone, WhatsApp.
- **Contato** (depois de enriquecer): tem e-mail, tem rede social, situação do site (ativo, parado, erro), score de contato mínimo.
- **Nota** do Google (de/até, atalho ≥ 4,5) e **número de avaliações**.
- **Ordenar** por relevância, nome, nota, avaliações, endereço, cidade, distância ou score de contato.
- **Mapa** sincronizado com a lista. **Só área visível** filtra pelo que está na tela.

A URL guarda todos os filtros: copie e mande para alguém, ou salve nos favoritos.

### Exportar

**Exportar** baixa **exatamente o que está filtrado** em **Excel, CSV, JSONL ou GeoJSON** (para abrir em programas de mapa). Em **Colunas do export** você escolhe quais campos saem e em que ordem: nome, categoria, telefone, WhatsApp, site, endereço, bairro, cidade, UF, nota, avaliações, e-mail, Instagram, Facebook, LinkedIn, status do site, score de contato, coordenadas, link do Maps.

### Buscar e-mails e redes sociais (enriquecimento)

O Google Maps não traz e-mail. O enriquecimento visita o **site** de cada empresa e procura e-mail, telefone, WhatsApp, Instagram, Facebook e LinkedIn. Na faixa **Enriquecer agora** (ou automático ao fim da coleta), escolha:

| Abrangência | Quando usar |
|---|---|
| **Todos com site** | Primeira vez |
| **Só quem ainda não tem e-mail** | Completar uma rodada anterior |
| **Só desatualizados há 90+ dias** | Atualizar uma base antiga |

Também dá para ajustar quantos sites visitar ao mesmo tempo e um **máximo de sites** (0 = todos). Os dados da coleta original nunca são alterados; os contatos ficam num arquivo à parte. Linha de comando: `python -m maps_v2.enrich --out <pasta>` (ver [CLI](CLI.md#enriquecimento-de-contatos)).

### Comparar e juntar coletas (aba **Comparar**)

- **Comparar:** escolha duas coletas para ver o que é **novo** (abriu ou passou a aparecer), **removido** e **alterado** (telefone, site, nota…).
- **Combinar:** junta duas ou mais coletas numa só, sem repetidos. Em caso de conflito, fica a versão **mais completa** ou a **última coleta**.
- **Alerta automático** a cada nova coleta (*avise se mudou algo desde a anterior*): ⚠️ só pela linha de comando, com `--baseline <pasta-da-coleta-anterior>`.

---

## 7. Receitas prontas

**"Quero as clínicas veterinárias de Campinas que têm WhatsApp, numa planilha."**
Nova pesquisa → V2 → SP → adicionar *Campinas* → termo `clínica veterinária` → Iniciar Coleta → Explorar → WhatsApp: **Com** → Exportar → Excel.

**"Quero prospectar 3 segmentos em toda a Região Sul, com e-mail."**
Nova pesquisa → V2 → PR, SC, RS → termo `contabilidade, advocacia, imobiliária` → marque *Enriquecer contatos automaticamente* → Iniciar. Depois: Explorar → Com e-mail: **Com** → Exportar com as colunas Nome, E-mail principal, Telefone, Cidade.

**"Quero todas as academias da cidade de São Paulo, sem deixar nada de fora."**
Nova pesquisa → V2 → SP → adicionar *São Paulo* → termo `academia` → marque *Completar cidades grandes (tiling)* → Iniciar. Pela linha de comando, os dois passos são:

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo academia --cidades "Sao Paulo" --out out/SP-academia
```

```powershell
.venv\Scripts\python.exe run_parallel.py --uf SP --termo academia --cidades "Sao Paulo" --out out/SP-academia --tiling
```

**"Quero saber todo mês quais pizzarias abriram ou fecharam em SP."**
Colete uma vez. No mês seguinte, colete de novo numa pasta nova e vá em **Comparar** (ou use `--baseline` na linha de comando para gerar o alerta sozinho).

**"Quero o Brasil inteiro."**
Primeiro um teste: **Todos os 27** com *Limite de municípios* = 10. Depois sem limite, com tempo: são ~2–3 h com o ritmo padrão. Se precisar parar, use **Máx. minutos** e continue depois pelo **Histórico → Continuar** ou pela linha de comando (§5).

---

## 8. Checklist antes de iniciar

- [ ] **Termo:** é o nome do tipo de lugar, como alguém buscaria no Maps?
- [ ] **Vários termos?** Separados por vírgula, até 8, motor V2.
- [ ] **Onde:** uma cidade / várias / um estado / vários / Brasil. Para cidades em estados diferentes, use a linha de comando ou faça uma coleta por estado.
- [ ] **Motor:** V2, a menos que seja uma cidade só e você queira as páginas de detalhe (V1).
- [ ] **Teste primeiro:** *Limite de municípios* = 10 antes de um estado grande ou do Brasil.
- [ ] **Cidades grandes a fundo?** Marque *Completar cidades grandes (tiling)* (V2, 1 termo) ou rode o `--tiling` depois da varredura.
- [ ] **Precisa de e-mail?** Marque *Enriquecer contatos automaticamente*.
- [ ] **Vai comparar com uma coleta antiga?** Guarde o nome/pasta da anterior.
- [ ] **Configurações no padrão** (Rate 2,5). Só mude se foi bloqueado (baixe) ou se tem vários IPs.
- [ ] **Deixe o computador ligado** e a janela do `iniciar.bat` aberta até terminar.

## 9. Tudo o que dá para fazer, num só lugar

| Possibilidade | Interface | Linha de comando |
|---|:---:|:---:|
| Termo do catálogo / digitado | ✅ | ✅ |
| Até 8 termos na mesma coleta | ✅ (V2) | ✅ |
| Uma cidade | ✅ | ✅ |
| Várias cidades do mesmo estado | ✅ | ✅ |
| Cidades de estados diferentes numa coleta | ✅ | ✅ |
| Estado inteiro | ✅ | ✅ |
| Vários estados | ✅ | ✅ |
| Brasil inteiro | ✅ | ✅ |
| Amostra (limite de cidades) / janela de tempo | ✅ | ✅ |
| Tiling nas cidades grandes | ✅ (V2, 1 termo) | ✅ |
| Retomar uma coleta interrompida | ✅ (Histórico → Continuar) | ✅ |
| Refazer cidades | ✅ | ✅ |
| Filtrar, ordenar, mapa | ✅ | — |
| Exportar Excel / CSV / JSONL / GeoJSON com colunas escolhidas | ✅ | CSV/JSONL gerados na pasta |
| Enriquecer e-mail e redes | ✅ | ✅ |
| Comparar duas coletas | ✅ | ✅ (`diff.py`) |
| Combinar coletas | ✅ | ✅ (`merge.py`) |
| Alerta automático contra a coleta anterior | — | ✅ (`--baseline`) |
| Auditoria da coleta | — | ✅ (`verify.py`) |
