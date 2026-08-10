#!/usr/bin/env python3
"""
AgentMesh Push Script — Push project to GitHub via Git Data API.

This script handles pushing large projects to GitHub when
direct git push over HTTPS is unreliable (timeout issues).

It uses the GitHub REST API (api.github.com) which is typically
reachable even when github.com:443 is not.
"""

import base64
import json
import os
import sys
import time
import zlib
from pathlib import Path
from typing import Dict, List, Tuple

import httpx


def load_token(token_file: str = ".github_token") -> str:
    """Load GitHub token from file, stripping whitespace."""
    token_path = Path(token_file)
    if token_path.exists():
        with open(token_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return line
    # Fallback to config.yaml
    config_path = Path("config.yaml")
    if config_path.exists():
        import yaml
        with open(config_path) as f:
            config = yaml.safe_load(f)
            return config.get("github", {}).get("token", "")
    return ""


def get_repo_info(owner: str, repo: str, token: str) -> Dict:
    """Get repository information."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    r = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}",
        headers=headers,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def get_ref(owner: str, repo: str, ref: str, token: str) -> Dict:
    """Get a Git reference."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    r = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}/git/refs/{ref}",
        headers=headers,
        timeout=30,
    )
    if r.status_code in (404, 409):
        return {}
    r.raise_for_status()
    return r.json()


def create_blob(owner: str, repo: str, content: bytes, token: str) -> str:
    """Create a Git blob and return its SHA."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    body = {
        "content": base64.b64encode(content).decode("ascii"),
        "encoding": "base64",
    }
    r = httpx.post(
        f"https://api.github.com/repos/{owner}/{repo}/git/blobs",
        headers=headers,
        json=body,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["sha"]


def create_tree(owner: str, repo: str, base_tree: str, entries: List[Dict], token: str) -> str:
    """Create a Git tree and return its SHA."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    body = {"tree": entries}
    if base_tree:
        body["base_tree"] = base_tree
    r = httpx.post(
        f"https://api.github.com/repos/{owner}/{repo}/git/trees",
        headers=headers,
        json=body,
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["sha"]


def create_commit(owner: str, repo: str, message: str, tree_sha: str, parents: List[str], token: str) -> str:
    """Create a Git commit and return its SHA."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    body = {
        "message": message,
        "tree": tree_sha,
        "parents": parents,
    }
    r = httpx.post(
        f"https://api.github.com/repos/{owner}/{repo}/git/commits",
        headers=headers,
        json=body,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["sha"]


def update_ref(owner: str, repo: str, ref: str, sha: str, token: str) -> None:
    """Update a Git reference."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    body = {"sha": sha, "force": False}
    r = httpx.patch(
        f"https://api.github.com/repos/{owner}/{repo}/git/refs/{ref}",
        headers=headers,
        json=body,
        timeout=30,
    )
    r.raise_for_status()


def collect_files(root: str, exclude_patterns: List[str] = None) -> List[Tuple[str, bytes]]:
    """Collect all files in a directory for pushing."""
    if exclude_patterns is None:
        exclude_patterns = [
            "__pycache__", ".pyc", ".pyo", ".git", ".venv", "venv",
            "node_modules", ".env", ".github_token", "data/logs",
            "data/projects", "*.egg-info", ".pytest_cache",
            ".mypy_cache", ".ruff_cache", "dist", "build",
        ]

    files = []
    root_path = Path(root)

    for file_path in root_path.rglob("*"):
        if file_path.is_file():
            rel_path = file_path.relative_to(root_path)
            parts = str(rel_path).replace("\\", "/")

            # Check exclusions
            excluded = False
            for pattern in exclude_patterns:
                if pattern in parts:
                    excluded = True
                    break
            if excluded:
                continue

            try:
                content = file_path.read_bytes()
                files.append((parts, content))
            except Exception as e:
                print(f"  [SKIP] {parts}: {e}")

    return files


def push_via_api(
    owner: str,
    repo: str,
    project_dir: str,
    branch: str = "main",
    token: str = "",
    commit_message: str = "Initial commit",
) -> bool:
    """
    Push a project directory to GitHub using the Git Data API.

    Args:
        owner: GitHub username or organization
        repo: Repository name
        project_dir: Local project directory path
        branch: Target branch (default: main)
        token: GitHub personal access token
        commit_message: Commit message
    """
    if not token:
        token = load_token()
    if not token:
        print("ERROR: No GitHub token found")
        return False

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "agentmesh-push-script/1.0",
    }

    print(f"Pushing to {owner}/{repo} on branch '{branch}'...")
    print(f"Project directory: {project_dir}")

    # Get current HEAD ref
    ref_data = get_ref(owner, repo, f"heads/{branch}", token)
    base_tree_sha = ""
    parent_commit_sha = ""

    if ref_data:
        commit_sha = ref_data["object"]["sha"]
        # Get the commit to find its tree
        r = httpx.get(
            f"https://api.github.com/repos/{owner}/{repo}/git/commits/{commit_sha}",
            headers=headers,
            timeout=30,
        )
        if r.status_code == 200:
            commit_data = r.json()
            base_tree_sha = commit_data["tree"]["sha"]
            parent_commit_sha = commit_sha
            print(f"Base tree SHA: {base_tree_sha[:8]}")
            print(f"Parent commit: {parent_commit_sha[:8]}")

    # Collect files
    files = collect_files(project_dir)
    print(f"\nCollected {len(files)} files")

    # Create blobs in batches (max 100 per tree)
    tree_sha = base_tree_sha
    batch_size = 50

    for i in range(0, len(files), batch_size):
        batch = files[i:i + batch_size]
        entries = []

        for path, content in batch:
            try:
                blob_sha = create_blob(owner, repo, content, token)
                entries.append({
                    "path": path,
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob_sha,
                })
                print(f"  [{len(entries)}/{len(batch)}] {path} -> {blob_sha[:8]}")
            except Exception as e:
                print(f"  [ERROR] {path}: {e}")

        if entries:
            tree_sha = create_tree(owner, repo, tree_sha, entries, token)
            print(f"  Tree SHA: {tree_sha[:8]}")
            time.sleep(0.5)  # Rate limit protection

    # Create commit
    parents = [parent_commit_sha] if parent_commit_sha else []
    commit_sha = create_commit(owner, repo, commit_message, tree_sha, parents, token)
    print(f"\nCommit SHA: {commit_sha}")

    # Update ref
    update_ref(owner, repo, f"heads/{branch}", commit_sha, token)
    print(f"Updated refs/heads/{branch} -> {commit_sha[:8]}")

    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Push project to GitHub via Git Data API")
    parser.add_argument("--owner", "-o", required=True, help="GitHub owner")
    parser.add_argument("--repo", "-r", required=True, help="Repository name")
    parser.add_argument("--dir", "-d", default=".", help="Project directory")
    parser.add_argument("--branch", "-b", default="main", help="Target branch")
    parser.add_argument("--token", "-t", help="GitHub token (or use .github_token file)")
    parser.add_argument("--message", "-m", default="Initial commit", help="Commit message")

    args = parser.parse_args()

    success = push_via_api(
        owner=args.owner,
        repo=args.repo,
        project_dir=args.dir,
        branch=args.branch,
        token=args.token,
        commit_message=args.message,
    )

    if success:
        print(f"\n✅ Successfully pushed to https://github.com/{args.owner}/{args.repo}")
    else:
        print("\n❌ Push failed")
        sys.exit(1)
