# Avaliação de UX — 27/11/2026

Versão com prints: página "Avaliação de UX do VEX" (Artifact). Esta é a cópia em texto.

**Como foi feita:** percurso cognitivo com uma persona leiga ("Ana", agência de marketing em Campinas, sem terminal), heurísticas de Nielsen e auditoria de termos, no navegador do app em 1440×900, 375×812 e tema escuro. As coletas reais de `out/` foram copiadas para uma pasta descartável, e o servidor rodou com `VEX_SEM_REDE=1`, então nenhum job chegou ao Google.

**Resumo:** a interface é capaz, e as 6 tarefas têm caminho. O problema é a linguagem e alguns tropeços no caminho. Quase tudo se resolve com texto, padrões e posição dos campos.

Severidade (Nielsen): 4 catastrófico · 3 grave · 2 médio · 1 cosmético. Total: 6 graves, 8 médios, 6 cosméticos.

## Tarefas

| # | Tarefa | Resultado | Onde tropeça |
|---|---|---|---|
| T1 | Primeira coleta: pet shops em Campinas | consegue, com tropeços | busca do catálogo barulhenta, dica do V1, "Próximo" fora da tela, estimativa "~2 s", e-mails ligados sem pedir |
| T2 | SP inteiro, testando antes | consegue | nada sugere testar antes |
| T3 | WhatsApp + nota ≥ 4,5 em Excel | consegue | Excel é o 2º item, sem contagem |
| T4 | E-mails dessas empresas | trava | não dá para buscar só dos filtrados; sem estimativa |
| T5 | O que mudou desde o mês passado | consegue, sabendo o caminho | sem "Repetir esta coleta"; alerta só no terminal |
| T6 | Continuar coleta que parou | consegue | — |

## Problemas

| Id | Sev. | Problema | Onde | Mudar |
|---|---|---|---|---|
| U1 | 3 | "Próximo" sai da tela em 1440×900 | Nova pesquisa → Localização | barra do assistente fixa |
| U2 | 3 | Dica "V1 para uma cidade" leva ao motor que para em ~120 | Motor, Guia Rápido | V2 padrão "Busca completa"; V1 no avançado |
| U3 | 3 | Coleta aparece como um código (ex.: `3f9a1c2b7d4e`); nome diferente em cada tela | seletor do topo | "Termo · UF/cidades · data" em todo lugar |
| U4 | 3 | Mapa abre no Atlântico; pontos com coordenada errada no oceano | Explorar → Mapa | enquadrar os dados; investigar pontos fora da UF |
| U5 | 3 | E-mails ligados por padrão e fora da Revisão; sem "só os filtrados" | Configurações, Revisão, Enriquecer | desligado por padrão; "Só os N filtrados"; estimativa |
| U6 | 3 | Termos técnicos no caminho principal | várias | glossário + mover para avançado |
| U7 | 2 | Busca "pet" traz tapetes/inspetores; duplicados; categorias em snake_case | Descoberta, Pesquisa | início de palavra; sem duplicados; categoria legível |
| U8 | 2 | Duas etapas para o mesmo termo | Nova pesquisa | 6 → 4 etapas |
| U9 | 2 | Avançado invertido (Workers/Concorrência/Taxa à mostra, Máx. minutos escondido) | Configurações | inverter |
| U10 | 2 | Dois filtros "Site"; filtros de contato numa coleta sem contatos | Explorar → Filtros | "Situação do site"; esconder grupo sem contatos |
| U11 | 2 | Regiões "N NE SE S CO"; SE = Sudeste e Sergipe | Localização | nomes por extenso |
| U12 | 2 | Estimativa "~2 s" irreal | Revisão | somar preparo; e-mails à parte |
| U13 | 2 | Histórico: "12 lugares" numa coleta de dezenas de milhares; "Acompanhar" em concluída; sem "Abrir resultados" | Histórico | contagem real; "Abrir resultados"; "Repetir" |
| U14 | 2 | Cabeçalho do Histórico ilegível | Histórico | cor de texto do cabeçalho |
| U15 | 1 | Excel não é o primeiro; sem contagem | Exportar | "Excel (N linhas)" primeiro |
| U16 | 1 | Celular: etapas só em ícones; busca global fora do Explorar | celular | "Etapa 2 de 4: …"; busca só no Explorar |
| U17 | 1 | Textos de desenvolvedor ("lista.json", "API docs", aba "Execução" que não existe, botão duplicado) | várias | reescrever |
| U18 | 1 | Ícones da lista sem legenda; ícone repetido | Explorar → Lista | dica e legenda |
| U19 | 1 | Sem tema escuro | todas | baixa prioridade |
| U20 | 1 | Fonte do mapa vem de demotiles.maplibre.org (404) | Mapa | servir a fonte localmente |

**Pontos fortes:** Explorar no celular; erro claro com "Continuar"; URL guarda filtros; 0 botões sem nome e 0 campos sem rótulo; Comparar com estado vazio claro; "deixe vazio para varrer o estado" bem explicado.

## Glossário

| Hoje | Proposto |
|---|---|
| dataset · `3f9a1c2b7d4e` | Coleta · *Pizzarias · SP · 01/11* |
| Descoberta + Pesquisa | O que buscar |
| Navegador Geográfico | Onde buscar |
| Motor V2 / V1 | Busca completa (recomendado) / Busca detalhada |
| Taxa (req/s) · Rate | Velocidade |
| Workers (processos Chrome) | Navegadores ao mesmo tempo |
| Concorrência por worker | Buscas simultâneas |
| Consultas extras | Buscas extras em cidades pequenas |
| Completar cidades grandes (tiling) | Completar cidades grandes |
| Refazer municípios · checkpoint | Coletar de novo as cidades já feitas |
| Máx. minutos | Parar depois de N minutos |
| Enriquecer contatos · dataset bruto · cache | Buscar e-mails e redes sociais |
| Score de contato | Qualidade do contato (0–100) |
| Site: Ativo/Parado/Erro | Situação do site |
| Só área visível | Só o que está no mapa |
| N · NE · SE · S · CO | Norte · Nordeste · Sudeste · Sul · Centro-Oeste |
| Acompanhar (concluída) | Abrir resultados |
| Visão atual (Excel) | Excel (N linhas) |

## Ordem recomendada

**Ganhos rápidos:** glossário; "Próximo" fixo; nome legível da coleta; e-mails desligados por padrão e na Revisão; campos técnicos para o avançado; dica do V1; mapa enquadra; busca do catálogo; estimativa com preparo; Excel primeiro; contraste do Histórico.

**Estrutura (com OK, item por item):** assistente em 4 etapas (O que buscar → Onde buscar → Opções → Revisar e iniciar); "só os filtrados" nos e-mails; Histórico com "Abrir resultados" e "Repetir esta coleta"; grupo Contato só com contatos; busca global só no Explorar; pontos fora da UF; tema escuro.
