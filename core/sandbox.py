from __future__ import annotations

from typing import Any


def build_sandbox_pod_manifest(
    *,
    run_id: str,
    image: str = "sample-registry/agent-sandbox:1.0.0",
    runtime_class: str = "gvisor",
    command: list[str] | None = None,
) -> dict[str, Any]:
    """Build a Kubernetes pod spec isolated via gVisor or Kata Containers."""
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": f"sandbox-{run_id[:12]}",
            "labels": {
                "app.kubernetes.io/component": "agent-sandbox",
                "agent-platform.io/run-id": run_id,
            },
        },
        "spec": {
            "runtimeClassName": runtime_class,
            "restartPolicy": "Never",
            "automountServiceAccountToken": False,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 10001,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "nodeSelector": {"agent-platform.io/pool": "sandbox"},
            "containers": [
                {
                    "name": "runner",
                    "image": image,
                    "command": command or ["pytest", "-q"],
                    "securityContext": {
                        "allowPrivilegeEscalation": False,
                        "readOnlyRootFilesystem": True,
                        "capabilities": {"drop": ["ALL"]},
                    },
                    "resources": {
                        "limits": {"cpu": "1000m", "memory": "1Gi"},
                        "requests": {"cpu": "250m", "memory": "256Mi"},
                    },
                }
            ],
        },
    }
