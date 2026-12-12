# InvenTree local setup scripts

These scripts repeat the local setup that is recorded in `../inventree-day1.cast`.
They use Docker Compose and the official InvenTree image, so you do not build
the Python or frontend code on the host.

## What the recording does

The cast shows this order of commands:

1. `git clone https://github.com/inventree/InvenTree.git inventree-src`
2. `git checkout 661af73`
3. `cd inventree-src/contrib/container`
4. `cp -n .env.example .env` (this does nothing on this repo version, see the note below)
5. `sed -i 's|^INVENTREE_SITE_URL=.*|INVENTREE_SITE_URL="http://localhost"|' .env`
6. `docker compose up -d`
7. `docker compose ps`
8. `docker compose exec inventree-server invoke superuser`
9. Django shell call to read or create an API token
10. Checks: `/api/part/` with the token, and `SELECT count(*) FROM part_part;`

Two notes from the recording:

- At commit `661af73` the `contrib/container` folder holds a `.env` file, but no
  `.env.example`. So the `cp` step fails and the `&&` chain stops, but the
  `sed` step edits the `.env` that is already there. The scripts handle both
  cases.
- `python manage.py createsuperuser` fails in the container, because
  `manage.py` is not in the work folder. Use `invoke superuser` instead.

## Scripts

| Script | What it does |
| --- | --- |
| `config.env` | Settings: install folder, commit, site address, ports |
| `01-prereqs.sh` | Installs git, curl, docker and the compose plugin (needs sudo) |
| `02-fetch-source.sh` | Clones InvenTree and checks out commit `661af73` |
| `03-start-stack.sh` | Sets the site URL and ports in `.env`, starts the stack, waits for health; `--check` only validates the compose file |
| `04-create-admin.sh` | Creates the admin user; asks for name, email, password, or takes them as 3 arguments |
| `05-get-token.sh` | Creates an API token for a user and shows it one time |
| `06-health-check.sh` | Checks the web page, the API and the database; writes a proof file |
| `90-stop-stack.sh` | Stops the stack (`--wipe` also deletes the data) |
| `91-logs.sh` | Follows the container logs |
| `setup.sh` | Runs 02 and 03, then prints the next steps |
| `extract_cast_commands.py` | Reads the cast file and prints the typed commands |

## Quick start

```bash
cd ~/Downloads/inventree-setup
chmod +x *.sh
./setup.sh --prereqs     # first time only; needs sudo for docker
./04-create-admin.sh admin admin@localhost 'YourStrongPassword'
./05-get-token.sh admin  # create an API token
./06-health-check.sh     # check and write the proof file
```

Then open http://localhost in the browser and log in as that admin user.

## API token: read this first

InvenTree 1.7.x stores version 2 tokens: the `key` field holds only the token
identifier, and the secret is saved as a hash. So the method in the recording

```python
t, _ = ApiToken.objects.get_or_create(user=u, name='lab-cli')
print(t.key)
```

prints an identifier, and the API answers `{"detail": "Invalid token."}`. The
recording hits this error as well. The full token is the `t.token` property, and
it can be read only once, right after creation:

```python
ApiToken.objects.filter(user=u, name='lab-cli').delete()
t = ApiToken.objects.create(user=u, name='lab-cli')
print(t.token)   # inv-2-<id>.<secret>-<date>
```

`05-get-token.sh` does this and saves the token to `evidence/.lab_env`.
Use it in calls as `Authorization: Token inv-2-...`.

## Settings

Change `config.env`, or pass the values in the shell:

```bash
INVENTREE_HOME=/opt/inventree ./setup.sh
```

Defaults:
- Source: `$HOME/inventree-lab/inventree-src`
- Site address: `http://localhost`
- Ports: 80 and 443 (must be free; the proxy uses them)
- Data: the `INVENTREE_EXT_VOLUME` folder from `.env` in `contrib/container`

## Blank page in the browser

Symptom: the browser opens `http://localhost` but the page has no style and no
form, and stays empty.

Cause: the folder `/var/www/static` in the proxy container is empty. The page
loads, but its JavaScript and CSS files answer 404. The init script does not
always fill that folder.

Fix:

```bash
cd ~/inventree-lab/inventree-src/contrib/container
docker compose exec -T inventree-server \
  python src/backend/InvenTree/manage.py collectstatic --noinput
```

The output ends with a line like `705 static files copied`. Reload the browser.
`03-start-stack.sh` now checks this folder and runs the command when it is
empty. `06-health-check.sh` has step 2b for it.

Note: `http://127.0.0.1` and the LAN address do not answer, because `.env` sets
`INVENTREE_SITE_URL="http://localhost"`. Use `http://localhost`.

## If something fails

1. Run `./91-logs.sh` and read the last lines.
2. Run `docker compose ps` in `contrib/container` and look for `unhealthy`.
3. Port 80 is busy: stop the other web server, or set `INVENTREE_HTTP_PORT=8080`
   in `.env`, then run `docker compose up -d` again.
4. Disk: the images need about 1 GB, and the source clone about 600 MB.
   Run `df -h` first. If the disk is nearly full, set
   `INVENTREE_HOME=/path/with/space` in `config.env`.
5. Check the compose file without starting anything:
   `./03-start-stack.sh --check`

## The cast file

`extract_cast_commands.py` turns the recording into text:

```bash
python3 extract_cast_commands.py ../inventree-day1.cast commands_raw.txt
```

`commands_raw.txt` is the output of one run. The recording types long blocks
(heredocs and `{ ... } | tee ... }` groups), so the text is a guide, not a
script. These `.sh` files hold the same commands in a form you can run.
