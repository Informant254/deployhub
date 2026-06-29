# DeployHub

**Self-hosted Vercel/Railway alternative. Zero monthly cost. Full control.**

Deploy any project with a single command. GitHub webhooks for auto-deploy on push.

## Quick Start

### Option 1: Docker (recommended)
```bash
git clone https://github.com/Informant254/deployhub.git
cd deployhub
docker-compose up -d
```

### Option 2: Direct install on VPS
```bash
git clone https://github.com/Informant254/deployhub.git
cd deployhub
sudo bash scripts/setup.sh
```

### Option 3: Local testing
```bash
cd deployhub/server
pip install -r requirements.txt
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
```

## Deploy a Project

### Via API
```bash
curl -X POST http://localhost:8000/api/deploy \
  -H "Content-Type: application/json" \
  -d '{
    "project_name": "my-app",
    "repo_url": "https://github.com/user/repo.git",
    "branch": "main",
    "framework": "nextjs",
    "port": 3000
  }'
```

### Via Dashboard
Open http://localhost:8000 in your browser and fill in the form.

### Auto-deploy on push
1. Go to your GitHub repo → Settings → Webhooks
2. Add webhook: `http://YOUR_SERVER:8000/api/webhook/github`
3. Set `GITHUB_WEBHOOK_SECRET` in deployhub config
4. Push to main → auto-deploys!

## Supported Frameworks
- **Next.js** — npm build + start
- **FastAPI** — pip install + uvicorn
- **Static HTML** — serve directly
- **Any** — custom build command

## Architecture

```
GitHub Push → Webhook → DeployHub API → Build → Deploy → Nginx Proxy
```

- GitHub sends webhook on push
- DeployHub clones repo, installs deps, builds
- Starts service on assigned port
- Nginx reverse-proxies to the running service
- Custom domain per project (optional)

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/api/deploy` | POST | Trigger deployment |
| `/api/deploy/{id}` | GET | Get deploy status |
| `/api/deploy/{id}/logs` | GET | Get deploy logs |
| `/api/projects` | GET | List all projects |
| `/api/projects/{name}` | GET | Get project details |
| `/api/projects/{name}` | DELETE | Delete project |
| `/api/webhook/github` | POST | GitHub webhook handler |
| `/api/health` | GET | Health check |

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `DEPLOYMENTS_DIR` | `/var/deployhub/deployments` | Where deployments are stored |
| `PROJECTS_DIR` | `/var/deployhub/projects` | Where projects are cloned |
| `DOMAIN_BASE` | `localhost` | Base domain for projects |
| `SERVER_IP` | `localhost` | Server public IP |
| `GITHUB_WEBHOOK_SECRET` | (empty) | Secret for webhook verification |

## Why Self-Host?

- **Vercel**: $20/mo per seat for Pro, limits on serverless functions
- **Railway**: $5/mo minimum, usage-based billing adds up fast
- **DeployHub**: $0/mo after initial VPS cost, unlimited deployments, full control

## License

MIT
