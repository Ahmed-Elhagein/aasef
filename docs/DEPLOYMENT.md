# Deployment

AASEF ships as one Docker image (API + built frontend). The same `docker compose` setup runs on a laptop and on a server.

**Resources measured on the full 2006-2020 record**: training peaks at about 1.4 GB RAM and takes about 2 minutes on
2 CPU cores; the running service uses about 0.9 GB. Use a host with **at least 2 GB RAM (4 GB recommended)**.
Free tiers with 512 MB (for example Render Free, Koyeb) are too small.

## 1. Get the data
Download the dataset from Mendeley Data: Byrne R., MacArtain P., *Vestas V52 Wind Turbine, 10-minute SCADA Data, 2006-2020*,
[doi:10.17632/tm988rs48k.2](https://doi.org/10.17632/tm988rs48k.2), CC BY 4.0. Put the `.xlsx` (or `.csv`) in `input/`.
The file is not committed to Git (see `.gitignore`).

## 2. Local (any OS with Docker Desktop)
```bash
cp .env.example .env        # set AASEF_SECRET (python -c "import secrets; print(secrets.token_hex(32))") and ADMIN_PASSWORD
docker compose up -d --build   # builds the frontend, trains during the build if input/ has the file, then serves
open http://localhost:8000
```
Without Docker, see the README (`pip install -r requirements.txt`, `prepare_data`, `train`, `uvicorn`, `npm run dev`).

## 3. Live URL on a cloud VM (recommended)

Any Ubuntu VM with 2 vCPU / 4 GB works (Azure, AWS, Google Cloud, DigitalOcean, Oracle Cloud). Example with
**Azure for Students** ($100 credit, no credit card, university e-mail):

1. **Create the VM**: Azure portal → Virtual machines → Create. Image *Ubuntu Server 24.04 LTS*, size *B2s* (2 vCPU, 4 GB)
   or larger, authentication with an SSH key. Inbound ports: 22, 80, 443.
2. **Give it a name**: VM → Overview → DNS name → set a label, e.g. `aasef-demo`. Your address becomes
   `aasef-demo.<region>.cloudapp.azure.com`.
3. **Install Docker and get the code**:
   ```bash
   ssh azureuser@aasef-demo.<region>.cloudapp.azure.com
   curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER && exit   # log in again afterwards
   git clone https://github.com/<team>/aasef.git && cd aasef
   ```
4. **Copy the data** from your computer: `scp VestasV52_*.xlsx azureuser@aasef-demo.<region>.cloudapp.azure.com:~/aasef/input/`
5. **Configure**: `cp .env.example .env`, then set `AASEF_SECRET`, `ADMIN_PASSWORD`, `DOMAIN=aasef-demo.<region>.cloudapp.azure.com`,
   optionally `AASEF_DEMO_PASSWORD` (creates `engineer@aasef.local` and `viewer@aasef.local` for evaluators) and `ANTHROPIC_API_KEY`.
6. **Start with HTTPS**:
   ```bash
   docker compose --profile https up -d --build
   docker compose logs -f aasef        # wait for "Application startup complete"
   ```
   Caddy obtains a Let's Encrypt certificate automatically. Open `https://aasef-demo.<region>.cloudapp.azure.com`.
7. **Upload the assistant documents** (Maintenance assistant screen, as admin), e.g. the NREL PDFs listed in the README.

Costs: check the provider's price calculator; stop (deallocate) the VM when it is not needed to save credit, and start it
again before the demo. Data, users and uploads survive restarts (Docker volumes).

Updates: `git pull && docker compose --profile https up -d --build`.
Retrain after changing the data: `docker compose run --rm aasef train && docker compose restart aasef`.
Backup: `docker run --rm -v aasef_aasef-var:/v -v $PWD:/b alpine tar czf /b/aasef-var.tgz -C /v .`

## 4. Railway

Works, but **not on the Free plan**: Free services are limited to 0.5 GB RAM and AASEF needs about 1 GB.
Use the Hobby plan (usage-based; with about 1 GB RAM running continuously expect roughly $10-20 a month; check
railway.com/pricing). `railway.json` in the repo tells Railway to build the Dockerfile and to use `/api/health`
as the health check.

1. Push the repository to GitHub (the data file is not in Git).
2. Railway → New project → Deploy from GitHub repo → pick the repository. Railway finds the Dockerfile.
3. Variables tab: `AASEF_SECRET`, `ADMIN_PASSWORD`, optionally `AASEF_DEMO_PASSWORD` and `ANTHROPIC_API_KEY`, and
   `AASEF_SCADA_URL` = a direct download link to the DkIT `.xlsx` or `.csv` (for example the file's download link on
   Mendeley Data, or a file you host). The build downloads it and trains, so the service starts ready; if the variable
   is not passed to the build, the first start downloads and trains instead (about 3 minutes).
4. Settings → Networking → Generate domain. That is your live URL (HTTPS included).
5. Add a Volume mounted at `/app/var`, and set `RAILWAY_RUN_UID=0` (the image runs as a non-root user, which cannot
   write to a Railway volume otherwise) and `AASEF_DOCS_DIR=/app/var/docs`. Without the volume, every deploy wipes the
   users, investigations, notes, exports and assistant documents. The live demo runs this way.
6. Before the demo, open the URL once and sign in.

## 5. Other options

| Platform | Notes |
|---|---|
| Hugging Face Spaces (Docker) | Requires a paid plan (PRO) for Docker Spaces. Put the data in `input/` (Git LFS) so training runs at build time; add `sdk: docker` and `app_port: 8000` to the Space's README front matter; set secrets in Space settings. Disk is not persistent: users and investigations reset on restart. |
| Render (paid instance), Fly.io, Cloud Run, Azure Container Apps | Use the Dockerfile; choose at least 2 GB RAM; the app reads `$PORT`; attach a volume to `/app/var` to keep the database |
| University server | `docker compose up -d --build` behind the university's reverse proxy |

## 6. Production checklist
- [ ] `AASEF_SECRET` is 32+ random characters (the service refuses to start otherwise)
- [ ] `ADMIN_PASSWORD` changed from any test value; demo accounts only if you want public access
- [ ] HTTPS in front (Caddy profile or provider TLS)
- [ ] Health check green: `curl https://<host>/api/health`
- [ ] Volumes backed up
- [ ] Wake the service and sign in once before a demo (first request after idle can be slow on sleeping platforms)

## Environment variables
| Variable | Default | Purpose |
|---|---|---|
| `AASEF_SECRET` | dev value | JWT signing key (required in production) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | `admin@aasef.local` / random | First admin, created on first start |
| `AASEF_DEMO_PASSWORD` | unset | Creates engineer and viewer demo accounts |
| `ANTHROPIC_API_KEY`, `AASEF_LLM_MODEL` | unset | Written answers in the assistant |
| `AASEF_CORS` | `http://localhost:5173` | Allowed origins when the frontend is served elsewhere |
| `AASEF_VAR_DIR` | `data/` (`/app/var` in Docker) | Database, imports, exports |
| `AASEF_FRONTEND_DIR` | `frontend/dist` | Built frontend to serve |
| `AASEF_DOCS_DIR` | `backend/rag/docs` | Approved documents |
| `AASEF_ENV` | unset (`production` in Docker) | Enables production checks |
| `AASEF_DEV_DATA` | unset | `1`: start with the development data generator |
| `PORT` | `8000` | Listening port inside the container |
| `DOMAIN` | unset | Public host name for the HTTPS profile |
| `AASEF_SCADA_URL` | unset | Direct link to the DkIT file, downloaded when `input/` is empty (build or first start) |
