# Teste real — 28/11/2026

Primeiro teste contra o Google Maps depois das correções de 27/11 (testes que disparavam coletas reais, disjuntor, retomada de cidades bloqueadas, abas, anti-bot). Feito pela própria interface (API local), numa pasta de demonstração separada, com o IP descansado desde a véspera.

**Cidade:** Campinas (SP) · **Termo:** `pet shop` · **Ritmo:** 1,5 busca/s · **Navegador:** Chrome do sistema via CDP.

## Resultado

| # | O que | Tempo | Buscas | Lugares | Erros |
|---|---|---:|---:|---:|---:|
| 1 | Busca detalhada (v1, rola a lista) | ~90 s | 26 rolagens, 6 lotes | 114 | 0 |
| 2 | Busca completa (v2, endpoint) | ~30 s (com preparo) | 14 | 278 | 0 |
| 3 | Completar cidades grandes (tiling, limite 150 buscas) | ~2 min | 156 (19 pedaços do mapa) | 1.196 no total | 0 |
| 4 | Buscar e-mails (amostra de 30 sites) | 32 s | 38 páginas | 5 e-mails, 15 com rede social | 10 sites fora do ar |

- Nenhum bloqueio (nada de 42 ou 43). Tempo de resposta do Google: mediana 1,3 s, 95% abaixo de 2,0 s.
- **Verificar** na interface: "Tudo certo com esta coleta"; cobertura telefone 91%, site 44%, nota 89%, coordenadas 100%.
- O **alerta** da coleta completa contra a detalhada registrou 1.082 lugares novos, 0 removidos e 114 alterados (os mesmos lugares, com campos a mais na busca completa).

## Comparação justa (só Campinas e só do termo)

A busca por pedaços do mapa cobre a borda do município e traz lugares das cidades vizinhas. Contando só o que tem endereço em Campinas e "pet" no nome ou na categoria:

| Modo | Total trazido | Em Campinas | Em Campinas e do termo |
|---|---:|---:|---:|
| Busca detalhada | 114 | 114 | 107 |
| Busca completa | 278 | 278 | 243 (2,3×) |
| + completar cidades grandes | 1.196 | 629 | 542 (5×) |

Fora de Campinas: Hortolândia 134, Sumaré 110, Paulínia 59, Valinhos 53, Itatiba 38, Jaguariúna 37, Vinhedo 36 e outras. A busca completa achou todos os 114 lugares da busca detalhada.

## O que o teste revelou (e foi corrigido no mesmo dia)

- **Mapa abrindo longe da cidade:** 2,2% dos pontos estavam longe da região. Eram lugares de outros estados que o Google devolve (Camboriú/SC, Maringá/PR) e lugares sem endereço com coordenada genérica, como o centro do Brasil. O enquadramento inicial passou a usar a faixa de 5% a 95% com folga; os pontos continuam no mapa.
- **Duas coletas com o mesmo nome:** mesmo termo, mesma cidade, mesmo dia. O nome da coleta passou a incluir a hora.
- **Comparar mostrava ids técnicos** no resumo: trocado pelos nomes das coletas.
- **Detalhe do lugar com jargão:** "Score", "com ponto", "Pasta (out/)", "Engine", "Tile" e o place_id saíram da vista principal; os campos técnicos ficaram em "Detalhes técnicos", recolhido.
- **Histórico:** a etapa "Busca principal" mostrava o total da coleta inteira (1.196); passou a mostrar o número da própria etapa (278).

## Para depois

- No completar cidades grandes, descartar (ou marcar) o que cai fora do polígono do município, em vez de deixar só o filtro de município para separar.
- Lugares sem endereço com coordenada genérica de estado (não só do centro do Brasil) ainda aparecem no mapa.

Os prints em `docs/img/` saíram desta coleta de demonstração, pela interface rodando localmente com o Chrome do sistema em modo invisível.
