#!/bin/bash
# Deploy AgentDesk to DeployHub
# Run this from the agentdesk repo directory

set -e

DEPLOYHUB_URL="${DEPLOYHUB_URL:-http://localhost:8000}"

echo "=== Deploying AgentDesk to DeployHub ==="

# Register the project
echo ""
echo "[1/2] Registering project..."

# Deploy backend
echo "Deploying backend..."
curl -s -X POST "$DEPLOYHUB_URL/api/deploy" \
  -H "Content-Type: application/json" \
  -d '{
    "project_name": "agentdesk-backend",
    "repo_url": "https://github.com/Informant254/agentdesk.git",
    "branch": "main",
    "build_command": "pip install -e \".[dev]\"",
    "output_dir": ".",
    "port": 8080,
    "framework": "fastapi"
  }' | python3 -m json.tool

# Deploy frontend
echo ""
echo "Deploying frontend..."
curl -s -X POST "$DEPLOYHUB_URL/api/deploy" \
  -H "Content-Type: application/json" \
  -d '{
    "project_name": "agentdesk-frontend",
    "repo_url": "https://github.com/Informant254/agentdesk.git",
    "branch": "main",
    "build_command": "npm install && npm run build",
    "output_dir": ".next",
    "port": 3000,
    "framework": "nextjs"
  }' | python3 -m json.tool

echo ""
echo "=== Deployment started! ==="
echo "Check status at: $DEPLOYHUB_URL"
echo "Or list projects: curl $DEPLOYHUB_URL/api/projects"
