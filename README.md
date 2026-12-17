# Queimadas & Fogo News

🔗 **Acesso ao Portal Web:** https://williamm4x.github.io/queimadas-news/  
📡 **Feed RSS:** https://williamm4x.github.io/queimadas-news/feed.xml

Projeto pessoal de newsletter técnico-científica automatizada (2x por semana — **terças e sextas às 08:00 BRT**) para acompanhamento de publicações, modelagem, softwares, sensoriamento remoto, políticas de manejo do fogo e eventos da área.

Entrega simultânea em **Portal Web estático com paginação por ranking (GitHub Pages + Feed RSS 2.0)** e **E-mail HTML responsivo**. No portal web, cada seção exibe primeiro as publicações mais bem ranqueadas (`#1`, `#2`, `#3`...) na página 1 e pagina as demais automaticamente nas páginas seguintes (6, 9, 12 ou todos por página).

## Cobertura de Fontes

1. **Artigos Científicos & Preprints**
   - **APIs abertas (busca ampla, sem restrição de revistas):** OpenAlex, Crossref, Semantic Scholar e arXiv (zero dependências externas em Python), com palavras-chave aderentes como *modelo de fogo*, *eventos de fogo*, *satélites e sensoriamento remoto* e *cicatrizes de fogo* (*burn scars*).
   - **Periódicos com feeds diretos / destaque:** **IEEE** (*TGRS*, *JSTARS*, *GRSL*, *GRSM*), **Elsevier** (*Remote Sensing of Environment*, *Environmental Modelling & Software*, *Forest Ecology and Management*, *STOTEN*, *Agric. Forest Met.*, *ISPRS*, *JAG*), **Nature Portfolio** (*Nature*, *Nature Communications*, *Nature Climate Change*, *Communications Earth & Environment*, *Scientific Reports*, *npj Natural Hazards*), **MDPI** (*Fire*, *Remote Sensing*, *Forests*, *Atmosphere*), **SciELO Brasil** (*Revista Árvore*, *Ciência Florestal*, *Floresta*, *RBMET*, *Acta Amazonica*, *Veredas do Direito*, *Saúde em Debate*), **IJWF** (*International Journal of Wildland Fire* — CSIRO) e **Copernicus** (*GMD*, *ESSD*, *NHESS*).
   - **Google Scholar:** coberto automaticamente pelas APIs abertas (OpenAlex/Crossref/Semantic Scholar) **e** via ingestão oficial de e-mails do **Google Scholar Alerts** por IMAP (`src/collectors/scholar_alerts.py`, sem scraping nem quebra de CAPTCHA) ou consulta opcional via SerpAPI.

2. **Modelos, Softwares & Código Aberto**
   - Monitoramento de releases e repositórios no GitHub: **WRF-SFIRE**, **ELMFIRE**, **Cell2Fire / C2F-W**, **ForeFire**, **SimFire**, **FARSITE/FlamMap**, **Spark**, organização **@terrabrasilis**, bibliotecas geoespaciais e datasets abertos.
   - Plataformas nacionais de modelagem/API: **FISC Brasil (CSR/UFMG)** e **Painel do Fogo 5.0 API (CENSIPAM)**.

3. **Sensoriamento Remoto, Satélites & Instituições Brasileiras**
   - **Sensores & Operacional:** NASA FIRMS, Copernicus GWIS/EFFIS/CAMS, NOAA, USFS, VIIRS, GOES-16/19, MTG FCI, FireSat, Global Fire Management Hub (FAO / FireHub).
   - **Grupos & Órgãos BR de referência:** **TerraBrasilis / DETER / PRODES / Programa Queimadas (INPE)**, **CIMAN Federal / CIMAN Virtual (Sala de Situação)**, **TREES Lab (INPE)**, **LASA / UFRJ (ALARMES)**, **CENSIPAM (Painel do Fogo)**, **CSR / UFMG (FISC Brasil)**, **MapBiomas Fogo / Monitor do Fogo**, **MMA (COMIF / Boletim do Fogo)**, **IBAMA / Prevfogo (Sisfogo)**, **ICMBio / CEMIF (PMIFs em UCs)** e **IPAM**.

4. **Ocorrências de Fogo no Brasil, Política de MIF & Agenda de Eventos/Cursos**
   - Mídia BR (Agência Brasil, G1, Folha, ((o))eco, InfoAmazonia, Mongabay) sobre Amazônia, Cerrado, Pantanal, Caatinga, Mata Atlântica e Pampa.
   - Política Nacional de Manejo Integrado do Fogo (**PNMIF — Lei nº 14.944/2024**), IBAMA/Prevfogo, ICMBio, Sisfogo, Fundo Amazônia e brigadistas florestais.
   - **Eventos, Cursos, Workshops & Escolas:** conferências, simpósios, encontros, videoconferências, reuniões, apresentações orais, pôsteres, **escolas de verão, escolas, cursos e workshops** em **Fogo, Geoinformática, Geotecnologias, Desenvolvimento de Software, Inteligência Artificial (IA) e Ciência de Dados** (incluindo Rede Fogo/YouTube, I CONFogo, GEOINFO, SBSR, FOSS4G, MundoGEO e Seminário Painel do Fogo).

## Execução Local (Python 3.10+, zero dependências externas)

```bash
# Rodar testes
python3 -m unittest discover -s tests -v

# Gerar a Edição Piloto #00 (Web + E-mail + RSS)
python3 -m src.pipeline --mode seed --seed-file data/seed_edition_00.json

# Rodar coleta ao vivo (sem gravar estado)
python3 -m src.pipeline --mode live --dry-run
```

## Ativando a Automação 2x/semana (GitHub Actions + GitHub Pages)

O workflow [.github/workflows/newsletter.yml](.github/workflows/newsletter.yml) já está agendado para `cron: "0 11 * * 2,5"` (**terças e sextas às 08:00 BRT**) e publica automaticamente o **Portal Web + Feed RSS** no GitHub Pages (com envio de e-mail **desativado por padrão**).

1. Crie um repositório no GitHub e faça push desta pasta (`branch main`).
2. Em **Settings → Pages**, selecione **Source: GitHub Actions** — portal disponível em https://williamm4x.github.io/queimadas-news/ (Feed RSS em https://williamm4x.github.io/queimadas-news/feed.xml).
3. *(Opcional)* Em **Settings → Secrets and variables → Actions**, configure segredos extras quando desejar:
   - **Resumos técnicos automáticos via LLM em PT-BR (opcional):** `GEMINI_API_KEY` *(ou `OPENAI_API_KEY`)*. Sem chave, o pipeline usa o sumarizador determinístico integrado.
   - **Busca ampla no Google Scholar (opcional):** crie alertas em [scholar.google.com/scholar_alerts](https://scholar.google.com/scholar_alerts) com pasta/label IMAP (`SCHOLAR_IMAP_HOST`, `SCHOLAR_IMAP_USER`, `SCHOLAR_IMAP_PASS`) ou defina `SERPAPI_API_KEY`.
   - **Envio por E-mail (desativado por padrão — opcional no futuro):** configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `EMAIL_FROM`, `EMAIL_TO` (ou `RESEND_API_KEY`) e habilite via `workflow_dispatch` ou no workflow.
