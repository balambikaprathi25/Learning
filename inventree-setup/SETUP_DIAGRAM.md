# InvenTree local setup: how it fits together

## 1. The browser talks to one port only

```
  Your browser                      Docker host (this computer)
  ─────────────                     ───────────────────────────
  http://localhost  ──── port 80 ──▶  inventree-proxy  (caddy)
                        ──── port 443 ─▶   │
                                           │ forwards to
                                           ▼
                                     inventree-server :8000
                                     (the web app + REST API)
```

The proxy is the only container that publishes a port. The app port 8000 stays
inside Docker, so the browser never talks to it directly.

## 2. The five containers

```
                     ┌──────────────────────────────────────────┐
                     │        docker network: inventree_default │
                     └──────────────────────────────────────────┘

  8000/tcp  ┌────────────────────┐      ┌────────────────────┐
            │ inventree-server   │      │ inventree-worker   │
  browser ─▶│ gunicorn + app     │      │ runs long jobs     │
            │ + REST API         │      │ (reports, imports) │
            └─────────┬──────────┘      └─────────┬──────────┘
                      │                           │
          reads and writes cache and database    │
                      │                           │
        ┌─────────────▼───────────┐   ┌───────────▼────────────┐
        │ inventree-db            │   │ inventree-cache        │
        │ postgres:17  :5432      │   │ redis:7-alpine  :6379  │
        │ parts, stock, orders    │   │ fast lookup + queues   │
        └─────────────┬───────────┘   └────────────────────────┘
                      │
                      ▼
        ./inventree-data/   (a folder on your disk)

        ┌────────────────────────────┐
        │ inventree-proxy (caddy)    │
        │ ports 80 and 443 on host   │
        └────────────────────────────┘
```

Start order: db and cache first (both must report healthy), then server, then
worker, then the proxy. If one step is not healthy, the next one waits.

## 3. What is on your disk

```
/home/balambika/
│
├── Downloads/inventree-setup/          the scripts I made
│   ├── config.env                      settings: folder, commit, address, ports
│   ├── 01-prereqs.sh                   git, curl, docker
│   ├── 02-fetch-source.sh              clone + checkout 661af73
│   ├── 03-start-stack.sh               .env, compose up, wait for health
│   ├── 04-create-admin.sh              admin user
│   ├── 05-get-token.sh                 API token (t.token, shown once)
│   ├── 06-health-check.sh              checks + proof file
│   ├── 90-stop-stack.sh 91-logs.sh     stop, read logs
│   ├── setup.sh                        runs 02 and 03
│   └── README.md  SETUP_DIAGRAM.md
│
└── inventree-lab/
    ├── inventree-src/                  the InvenTree source, 535 MB
    │   └── contrib/container/
    │       ├── docker-compose.yml      defines the five containers
    │       ├── .env                    settings for the containers
    │       ├── Caddyfile               proxy rules
    │       └── inventree-data/         database, uploads, static files
    │
    └── evidence/
        ├── bringup_evidence.txt        the output of the health check
        ├── .lab_env                    the API token (mode 600)
        └── .admin_password             the admin user and password (mode 600)
```

## 4. Two ways to log in

```
  Browser form                     Command line / script
  ─────────────                    ─────────────────────
  admin / password                 Authorization: Token inv-2-<id>.<secret>-<date>
       │                                        │
       ▼                                        ▼
  /web/login  ──────▶  API endpoint  ◀──────────┘
                     (for example /api/part/)
```

- The password is for the browser.
- The token is for HTTP calls and scripts. It is read from the file
  `evidence/.lab_env` as `TOKEN`.
- Version 2 tokens show the full value one time only. After that the server
  keeps a hash, so the value cannot be read again.

## 5. The confirm steps

```
  06-health-check.sh
    └─ 1. docker compose ps ............ are all five containers healthy?
    └─ 2. GET /......................... does the web page answer?
    └─ 3. GET /api/part/ with token .... does the API accept the login?
    └─ 4. SELECT count(*) FROM part_part  does the database answer?
```

If step 1 fails, read `./91-logs.sh`. If step 3 fails, make a new token with
`./05-get-token.sh admin`.

## 6. Start and stop

```
  start   ./03-start-stack.sh      starts the five containers again
  stop    ./90-stop-stack.sh       stops them, data is kept
  wipe    ./90-stop-stack.sh --wipe stops them and deletes ./inventree-data
  logs    ./91-logs.sh             follows the log of every container
```

Data survives a stop, because the database lives in `inventree-data/` on your
disk, not inside a container.
