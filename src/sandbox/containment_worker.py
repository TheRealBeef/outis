"""Trusted detached supervisor; command execution stays in containment.run."""
from __future__ import annotations

import asyncio
import json
import signal
import sys
import os
from pathlib import Path

# Absolute script path: workspace can't shadow src.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.atomic_io import atomic_write_json, atomic_write_text
from src.sandbox import containment


async def supervise(payload: dict) -> None:
    containment._store_path = lambda: Path(payload["store_path"])
    data = payload["spec"]
    data["required"] = frozenset(data["required"])
    spec = containment.ContainmentSpec(**data)
    info = payload["grant"]
    grant = containment.ContainmentGrant(
        id=info["id"], mechanism=info["mechanism"], workspace=spec.workspace,
        enforced=frozenset(info["enforced"]), degraded=tuple(info["degraded"]),
        unenforced_required=tuple(info["unenforced_required"]), owner=info["owner"],
        mode=info["mode"], spec=spec,
    )
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        loop.add_signal_handler(signal.SIGTERM, task.cancel)
        loop.add_signal_handler(signal.SIGINT, task.cancel)
    try:
        job = json.loads(Path(payload["job_store"]).read_text())[payload["job_id"]]
        published = json.loads(Path(payload["launch_path"]).read_text())
        saved = json.loads(Path(payload["authority_path"]).read_text())
        resource = payload["resource_identity"]
        launch = payload["launch_resource"]
        from src.tools.runtime.resources import ProcessLaunchResource, BackgroundJobResource
        from src.tools.runtime.process_resources import validate_launch_spec, validate_job_receipt
        typed_launch = ProcessLaunchResource.from_dict(launch)
        typed_job = BackgroundJobResource.from_dict(resource)
        typed_launch.validate()
        if payload.get("sandbox_job"):
            import dataclasses
            if spec.required != frozenset({containment.WALL_CLOCK}):
                raise ValueError("Sandbox job containment changed")
            validate_launch_spec(typed_launch, dataclasses.replace(spec, required=typed_launch.scope.required))
        else:
            validate_launch_spec(typed_launch, spec)
        supervisor = typed_job.processes[0]
        supervisor.validate()
        receipt = containment._load_records().get(grant.id)
        validate_job_receipt(typed_job, receipt)
        if (supervisor.identity.pid != os.getpid()
                or (typed_job.owner, typed_job.request_id, typed_job.thread_id) !=
                (typed_launch.owner, typed_launch.request_id, typed_launch.thread_id)
                or (published["authority"]["owner"], published["authority"]["request_id"], published["authority"]["session_id"]) !=
                (typed_job.owner, typed_job.request_id, typed_job.thread_id)):
            raise ValueError("Detached producer ownership changed")
        if (job.get("resource_identity") != resource or job.get("launch_resource") != launch
                or published.get("job") != resource or published.get("launch") != launch
                or saved.get("job") != resource or saved.get("authority") != published.get("authority")
                or published.get("containment_id") != grant.id
                or (receipt.get("owner"), receipt.get("mechanism"), receipt.get("mode"), receipt.get("workspace")) !=
                (grant.owner, grant.mechanism, grant.mode, spec.workspace)
                or info.get("external") is True
                or resource["containment_id"] != grant.id
                or resource["generation"] != launch["generation"]
                or receipt.get("launch_generation") != launch["generation"]):
            raise ValueError("Detached launch authority linkage mismatch")
        with open(payload["log_path"], "w", encoding="utf-8") as log:
            def capture(text):
                log.write(text)
                log.flush()
            result = await containment.run(grant, payload["command"], output_cb=capture)
        output = ""
        code = 124 if result.timed_out else result.exit_code
        if not result.release or not result.release.dead:
            code = 1
        report = {"containment": result.grant.to_dict(),
                  "teardown": result.release.to_dict() if result.release else {"dead": False},
                  "output_truncated": result.output_truncated,
                  "timed_out": result.timed_out}
        report["containment"]["executed"] = True
        if result.output_truncated:
            output = "\n…[output truncated by containment capture limit]…\n"
    except BaseException as exc:
        record = containment._load_records().get(grant.id, {})
        if not record.get("pid") and not record.get("release"):
            containment.release(grant, grace_s=0)
            record = containment._load_records().get(grant.id, {})
        output, code = f"background execution failed: {type(exc).__name__}: {exc}\n", 1
        report = {"containment": grant.to_dict(), "teardown": record.get("release") or {"dead": False},
                  "output_truncated": False}
        report["containment"]["executed"] = bool(record.get("execution_started"))
        if not record.get("containment_ready"):
            report["containment"].update(contained=False, enforced=[])
        if isinstance(exc, containment.ContainmentUnavailable):
            report.update(containment.unavailable_tool_result(exc, tool="bash"))
    if output:
        try:
            with open(payload["log_path"], "a", encoding="utf-8") as log:
                log.write(output)
        except OSError:
            # Log init failure must not hide completion metadata.
            sys.stderr.write(output)
    report["resource_identity"] = payload.get("resource_identity")
    atomic_write_json(payload["result_path"], report)
    atomic_write_text(payload["exit_path"], str(code if code is not None else 1))


if __name__ == "__main__":
    asyncio.run(supervise(json.load(sys.stdin)))
