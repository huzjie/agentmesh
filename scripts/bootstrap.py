#!/usr/bin/env python3
"""
AgentMesh Bootstrap Script — Initialize a new project from scratch.

Usage:
    python scripts/bootstrap.py
"""

import os
import sys
from pathlib import Path


def main():
    """Bootstrap AgentMesh project."""
    project_root = Path(__file__).parent.parent

    print("=" * 60)
    print("AgentMesh — Project Bootstrap")
    print("=" * 60)

    # Create required directories
    dirs = [
        "data/logs",
        "data/projects",
        "data/metrics",
        "data/reports",
        "data/agents",
        "data/workflows",
    ]
    for d in dirs:
        (project_root / d).mkdir(parents=True, exist_ok=True)
        print(f"  ✓ {d}/")

    # Check Python version
    py_version = sys.version_info
    if py_version < (3, 11):
        print(f"  ✗ Python 3.11+ required, found {py_version.major}.{py_version.minor}")
        sys.exit(1)
    print(f"  ✓ Python {py_version.major}.{py_version.minor}.{py_version.micro}")

    # Check config
    config_path = project_root / "config" / "default.yaml"
    if config_path.exists():
        print(f"  ✓ Config: config/default.yaml")
    else:
        print(f"  ✗ Config not found at config/default.yaml")

    # Check optional dependencies
    optional_deps = {
        "docker": "Docker sandbox support",
        "redis": "Redis message bus",
        "asyncpg": "PostgreSQL support",
    }
    for mod, desc in optional_deps.items():
        try:
            __import__(mod)
            print(f"  ✓ {desc}")
        except ImportError:
            print(f"  - {desc} (not installed, optional)")

    print("\n" + "=" * 60)
    print("Bootstrap complete! Next steps:")
    print("  1. Configure providers in config/default.yaml")
    print("  2. Start server: python -m agentmesh.api.server")
    print("  3. Or use CLI: agentmesh serve")
    print("  4. Open dashboard: http://localhost:8000")
    print("=" * 60)


if __name__ == "__main__":
    main()
