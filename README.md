# Ticket Finer

MVP em Python para monitorar o menor valor de passagens aereas em rotas fixas.

## O que ele faz

- Le rotas fixas de um arquivo `YAML`
- Consulta paginas de busca usando scraping com `Playwright`
- Salva historico em `SQLite`
- Detecta novo menor preco por rota e data
- Dispara alerta simples no console

## Estrutura

- `config/routes.yaml`: rotas monitoradas
- `src/ticket_finer/config.py`: leitura de configuracao e ambiente
- `src/ticket_finer/scraper_client.py`: integracao via scraping
- `src/ticket_finer/database.py`: persistencia SQLite
- `src/ticket_finer/monitor.py`: fluxo principal
- `src/ticket_finer/cli.py`: entrada pela linha de comando

## Requisitos

- Python 3.11+
- Chromium instalado pelo Playwright

## Instalacao

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m playwright install chromium
```

## Configuracao

Crie um arquivo `.env` com:

```env
FLIGHT_PROVIDER=scraping
DATABASE_URL=sqlite:///data/ticket_finer.db
SCRAPING_HEADLESS=true
SCRAPING_TIMEOUT_MS=45000
```

Se o seu Python nao tiver suporte a `sqlite3`, use:

```env
DATABASE_URL=json:///data/ticket_finer.json
```

Edite `config/routes.yaml` com as rotas desejadas.

Cada rota pode informar:

- `site`: `google_flights`, `skyscanner` ou `generic`
- `search_url`: URL que sera aberta no navegador
- `wait_selector`: seletor CSS opcional para aguardar o carregamento
- `price_selector`: seletor CSS opcional para capturar o bloco de precos
- `price_regex`: regex opcional para extrair os valores
- `carrier_selector`: seletor CSS opcional para companhias

Para `google_flights` e `skyscanner`, o projeto tenta abrir a pagina inicial do site e preencher a busca automaticamente com origem, destino e datas.

Para `generic`, o caminho mais simples e abrir a busca manualmente no site desejado e copiar a URL final de resultados para cada rota.

Se o site usar query string simples, voce tambem pode deixar placeholders como:

```text
https://example.com/search?from={origin}&to={destination}&date={departure_date}&return={return_date}
```

Exemplo rapido:

```yaml
routes:
  - origin: IGR
    destination: BRC
    departure_date: 2026-08-10
    return_date: 2026-08-20
    site: google_flights
    currency_code: BRL

  - origin: IGR
    destination: BRC
    departure_date: 2026-08-05
    return_date: 2026-08-18
    site: skyscanner
    currency_code: BRL
```

## Executar

```bash
PYTHONPATH=src python3 -m ticket_finer.cli run
```

## Painel Web

Para abrir um painel local que le o JSON ou SQLite e atualiza sozinho:

```bash
PYTHONPATH=src python3 -m ticket_finer.cli dashboard
```

Depois abra:

```text
http://127.0.0.1:8765
```

Voce tambem pode trocar host e porta:

```bash
PYTHONPATH=src python3 -m ticket_finer.cli dashboard --host 0.0.0.0 --port 8080
```

Por padrao, o dashboard tambem executa uma coleta em segundo plano a cada `21600` segundos, ou seja, `6 horas`.

Para escolher outro intervalo:

```bash
PYTHONPATH=src python3 -m ticket_finer.cli dashboard --poll-interval 1800
```

Para subir so o painel, sem novas buscas:

```bash
PYTHONPATH=src python3 -m ticket_finer.cli dashboard --poll-interval 0
```

No painel voce tambem pode:

- clicar em `Buscar Agora` para disparar uma coleta manual
- abrir o link salvo de cada observacao recente direto na tabela
- fazer uma busca avulsa dinamica informando origem, destino, datas, passageiros e os sites suportados

Sites suportados hoje no painel de busca dinamica:

- `Google Flights`
- `Skyscanner`
- `Kayak`
- `Decolar`
- `Viajanet`

A estrutura foi preparada para receber novos sites, mas scraping em muitos portais diferentes exige adaptacoes especificas por site.

O dashboard tambem possui paginacao para:

- rotas monitoradas exibidas na tela
- resultados da busca avulsa multi-site

## Exemplo de agendamento com cron

```bash
0 */6 * * * cd /home/lucas/Documents/ticket_finer && . .venv/bin/activate && PYTHONPATH=src python3 -m ticket_finer.cli run
```

## Proximos passos

- Enviar alerta por Telegram ou Discord
- Filtrar por companhia, bagagem ou numero de escalas
- Adicionar perfis prontos para Google Flights, Skyscanner ou Kayak
