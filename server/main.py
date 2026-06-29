"""DeployHub Server — our own Vercel/Railway alternative.

Handles GitHub webhooks, triggers builds, manages deployments.
Runs on any VPS or home server.
"""

import hashlib
import hmac
import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="DeployHub", description="Self-hosted deployment platform", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Config ---

DEPLOYMENTS_DIR = Path(os.getenv("DEPLOYMENTS_DIR", "/var/deployhub/deployments"))
PROJECTS_DIR = Path(os.getenv("PROJECTS_DIR", "/var/deployhub/projects"))
GITHUB_WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
DOMAIN_BASE = os.getenv("DOMAIN_BASE", "localhost")
SERVER_IP = os.getenv("SERVER_IP", "localhost")

DEPLOYMENTS_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)


# --- Models ---

class DeployRequest(BaseModel):
    project_name: str
    repo_url: str
    branch: str = "main"
    build_command: str = "npm run build"
    output_dir: str = ".next"
    env_vars: dict[str, str] = {}
    port: int = 3000
    framework: str = "nextjs"  # nextjs, fastapi, static


class DeployStatus(BaseModel):
    id: str
    project: str
    status: str  # pending, building, deploying, live, failed
    url: str | None = None
    started_at: str
    finished_at: str | None = None
    logs: list[str] = []
    commit_sha: str | None = None
    commit_msg: str | None = None


# In-memory store (use SQLite/Postgres in production)
deployments: dict[str, DeployStatus] = {}
projects: dict[str, dict] = {}


# --- Core Functions ---

def run_cmd(cmd: str, cwd: str = None) -> tuple[int, str]:
    """Run a shell command and return (exit_code, output)."""
    result = subprocess.run(
        cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=300
    )
    return result.returncode, result.stdout + result.stderr


def build_project(deploy_id: str, project: dict, repo_dir: str, branch: str):
    """Build a project — clone, install deps, build."""
    deploy = deployments[deploy_id]

    try:
        # Clone or pull repo
        project_dir = str(PROJECTS_DIR / project["name"])

        if os.path.exists(project_dir):
            # Pull latest
            deploy.logs.append(f"Pulling latest from {branch}...")
            code, out = run_cmd(f"git pull origin {branch}", cwd=project_dir)
            deploy.logs.append(out)
        else:
            # Clone
            deploy.logs.append(f"Cloning {project['repo_url']}...")
            code, out = run_cmd(f"git clone -b {branch} {project['repo_url']} {project_dir}")
            deploy.logs.append(out)
            if code != 0:
                deploy.status = "failed"
                deploy.logs.append("Clone failed!")
                return

        # Detect framework and build
        framework = project.get("framework", "nextjs")

        if framework == "nextjs":
            deploy.logs.append("Installing dependencies...")
            code, out = run_cmd("npm install", cwd=project_dir)
            deploy.logs.append(out)

            deploy.logs.append("Building...")
            build_cmd = project.get("build_command", "npm run build")
            code, out = run_cmd(build_cmd, cwd=project_dir)
            deploy.logs.append(out)

            if code != 0:
                deploy.status = "failed"
                deploy.logs.append("Build failed!")
                return

        elif framework == "fastapi":
            deploy.logs.append("Creating virtual environment...")
            code, out = run_cmd(f"python3 -m venv {project_dir}/venv", cwd=project_dir)
            deploy.logs.append(out)

            deploy.logs.append("Installing dependencies...")
            code, out = run_cmd(f"{project_dir}/venv/bin/pip install -e .", cwd=project_dir)
            deploy.logs.append(out)

        elif framework == "static":
            deploy.logs.append("Static site — no build needed.")

        # Start/restart the service
        deploy.status = "deploying"
        deploy.logs.append("Deploying...")

        # Generate unique port for this project
        port = project.get("port", 3000)
        project_slug = project["name"].lower().replace(" ", "-").replace("_", "-")
        deploy_url = f"http://{SERVER_IP}:{port}"

        # Create systemd service or docker container
        service_name = f"deployhub-{project_slug}"

        if framework == "nextjs":
            # Create startup script
            startup_script = f"""#!/bin/bash
cd {project_dir}
export PORT={port}
export HOSTNAME="0.0.0.0"
{project.get('build_command', 'npm run start')}
"""
            script_path = f"/etc/deployhub/{service_name}.sh"
            os.makedirs("/etc/deployhub", exist_ok=True)
            with open(script_path, "w") as f:
                f.write(startup_script)
            os.chmod(script_path, 0o755)

            # Kill existing process
            run_cmd(f"pkill -f '{service_name}' || true")

            # Start in background with nohup
            run_cmd(f"nohup bash {script_path} > /var/log/deployhub/{service_name}.log 2>&1 &")

        elif framework == "fastapi":
            startup_script = f"""#!/bin/bash
cd {project_dir}
{project_dir}/venv/bin/uvicorn backend.api.main:app --host 0.0.0.0 --port {port}
"""
            script_path = f"/etc/deployhub/{service_name}.sh"
            os.makedirs("/etc/deployhub", exist_ok=True)
            with open(script_path, "w") as f:
                f.write(startup_script)
            os.chmod(script_path, 0o755)

            run_cmd(f"pkill -f '{service_name}' || true")
            run_cmd(f"nohup bash {script_path} > /var/log/deployhub/{service_name}.log 2>&1 &")

        # Generate Nginx config
        nginx_conf = f"""server {{
    listen 80;
    server_name {project_slug}.{DOMAIN_BASE};

    location / {{
        proxy_pass http://127.0.0.1:{port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }}
}}
"""
        nginx_path = f"/etc/nginx/sites-available/{project_slug}"
        os.makedirs("/etc/nginx/sites-available", exist_ok=True)
        os.makedirs("/etc/nginx/sites-enabled", exist_ok=True)
        with open(nginx_path, "w") as f:
            f.write(nginx_conf)
        run_cmd(f"ln -sf {nginx_path} /etc/nginx/sites-enabled/{project_slug}")
        run_cmd("nginx -t && systemctl reload nginx || true")

        deploy.status = "live"
        deploy.url = deploy_url
        deploy.finished_at = datetime.now().isoformat()
        deploy.logs.append(f"Deployed! URL: {deploy_url}")

    except Exception as e:
        deploy.status = "failed"
        deploy.logs.append(f"Error: {str(e)}")
        deploy.finished_at = datetime.now().isoformat()


# --- API Endpoints ---

@app.post("/api/deploy")
async def trigger_deploy(req: DeployRequest, background_tasks: BackgroundTasks):
    """Trigger a new deployment."""
    deploy_id = str(uuid.uuid4())[:8]

    # Store project info
    projects[req.project_name] = {
        "name": req.project_name,
        "repo_url": req.repo_url,
        "branch": req.branch,
        "build_command": req.build_command,
        "output_dir": req.output_dir,
        "env_vars": req.env_vars,
        "port": req.port,
        "framework": req.framework,
    }

    # Create deployment record
    deploy = DeployStatus(
        id=deploy_id,
        project=req.project_name,
        status="pending",
        started_at=datetime.now().isoformat(),
        logs=["Deployment queued..."],
    )
    deployments[deploy_id] = deploy

    # Build in background
    background_tasks.add_task(
        build_project, deploy_id, projects[req.project_name], "", req.branch
    )

    return {"deploy_id": deploy_id, "status": "pending", "project": req.project_name}


@app.get("/api/deploy/{deploy_id}")
async def get_deploy(deploy_id: str):
    """Get deployment status."""
    if deploy_id not in deployments:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return deployments[deploy_id]


@app.get("/api/deploy/{deploy_id}/logs")
async def get_deploy_logs(deploy_id: str):
    """Get deployment logs (streaming)."""
    if deploy_id not in deployments:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return {"logs": deployments[deploy_id].logs}


@app.get("/api/projects")
async def list_projects():
    """List all deployed projects."""
    return {"projects": list(projects.values())}


@app.get("/api/projects/{name}")
async def get_project(name: str):
    """Get project details."""
    if name not in projects:
        raise HTTPException(status_code=404, detail="Project not found")
    return projects[name]


@app.delete("/api/projects/{name}")
async def delete_project(name: str):
    """Delete a project and stop its service."""
    if name not in projects:
        raise HTTPException(status_code=404, detail="Project not found")

    project_slug = name.lower().replace(" ", "-").replace("_", "-")
    service_name = f"deployhub-{project_slug}"

    # Stop service
    run_cmd(f"pkill -f '{service_name}' || true")
    run_cmd(f"rm -f /etc/deployhub/{service_name}.sh")
    run_cmd(f"rm -f /etc/nginx/sites-available/{project_slug}")
    run_cmd(f"rm -f /etc/nginx/sites-enabled/{project_slug}")
    run_cmd("nginx -t && systemctl reload nginx || true")

    # Remove project dir
    project_dir = str(PROJECTS_DIR / name)
    run_cmd(f"rm -rf {project_dir}")

    del projects[name]
    return {"status": "deleted"}


@app.post("/api/webhook/github")
async def github_webhook(request: Request, background_tasks: BackgroundTasks):
    """Handle GitHub webhook for auto-deploy on push."""
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    # Verify webhook secret
    if GITHUB_WEBHOOK_SECRET:
        expected = "sha256=" + hmac.new(
            GITHUB_WEBHOOK_SECRET.encode(), body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(body)

    # Only handle push events
    if request.headers.get("X-GitHub-Event") != "push":
        return {"status": "ignored", "event": request.headers.get("X-GitHub-Event")}

    repo_url = payload.get("repository", {}).get("clone_url", "")
    branch = payload.get("ref", "").replace("refs/heads/", "")
    commit_sha = payload.get("after", "")
    commit_msg = payload.get("head_commit", {}).get("message", "")

    # Find matching project
    matched_project = None
    for proj in projects.values():
        if proj["repo_url"] == repo_url:
            matched_project = proj
            break

    if not matched_project:
        return {"status": "no matching project"}

    # Create deployment
    deploy_id = str(uuid.uuid4())[:8]
    deploy = DeployStatus(
        id=deploy_id,
        project=matched_project["name"],
        status="pending",
        started_at=datetime.now().isoformat(),
        logs=[f"Auto-deploy triggered by push to {branch}"],
        commit_sha=commit_sha[:7],
        commit_msg=commit_msg,
    )
    deployments[deploy_id] = deploy

    # Build in background
    background_tasks.add_task(
        build_project, deploy_id, matched_project, "", branch
    )

    return {"deploy_id": deploy_id, "status": "pending"}


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "1.0.0", "service": "DeployHub"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
