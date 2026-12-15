"""Local Codex CLI transport. Never substitute another model for a failed request."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

try:
    import tomllib
except ImportError:  # Python 3.9/3.10
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]
MODEL = "gpt-6.3-astra"
SPECIALISTS = ("experiment", "workload", "grid_carbon", "publication")
ROLES = ("coordinator", *SPECIALISTS, "verifier")


class TeamError(RuntimeError):
    pass


def read_config(root=ROOT):
    base = root / ".codex"
    main = tomllib.loads((base / "config.toml").read_text(encoding="utf-8"))
    if main.get("model") != MODEL:
        raise TeamError(f"项目模型必须为 {MODEL}")
    found = {}
    for path in sorted((base / "agents").glob("*.toml")):
        role = tomllib.loads(path.read_text(encoding="utf-8"))
        if role.get("name") != path.stem or role.get("model") != MODEL:
            raise TeamError(f"{path.name} 角色名称或模型不匹配")
        if not all(str(role.get(k, "")).strip() for k in ("description", "developer_instructions")):
            raise TeamError(f"{path.name} 缺少职责")
        found[path.stem] = role
    if set(found) != set(ROLES):
        raise TeamError("角色清单不完整或包含未知角色")
    return found


def object_schema(fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


TEXT = {"type": "string"}
PLAN = object_schema(
    {"goal": TEXT, "acceptance": TEXT, "assignments": object_schema({k: TEXT for k in SPECIALISTS})}
)
REPORT = object_schema(
    {
        "status": {"type": "string", "enum": ["ok", "blocked"]},
        "summary": TEXT,
        "evidence": {"type": "array", "items": TEXT},
    }
)
REVIEW = object_schema(
    {
        "status": {"type": "string", "enum": ["pass", "revise", "blocked"]},
        "summary": TEXT,
        "evidence": {"type": "array", "items": TEXT},
        "redo": {"type": "array", "items": {"type": "string", "enum": list(SPECIALISTS)}},
    }
)


def native_cli():
    path = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if not path:
        raise TeamError("未找到 Codex CLI，请检查 codex.exe 或 codex 的 PATH")
    return path


def invoke(role, prompt, schema, write, timeout):
    """Return only the structured final answer and launch metadata, never a CLI transcript."""
    name = role["name"]
    if role["model"] != MODEL or name not in ROLES:
        raise TeamError("不允许使用其他模型或未注册角色")
    sandbox = "workspace-write" if write and name in SPECIALISTS else "read-only"
    with tempfile.TemporaryDirectory(prefix="research-team-") as tmp:
        result = Path(tmp) / "answer.json"
        contract = Path(tmp) / "schema.json"
        contract.write_text(json.dumps(schema), encoding="utf-8")
        command = [
            native_cli(),
            "exec",
            "--ephemeral",
            "--model",
            MODEL,
            "--sandbox",
            sandbox,
            "-c",
            "agents.max_depth=0",
            "--color",
            "never",
            "--output-schema",
            str(contract),
            "--output-last-message",
            str(result),
            "-",
        ]
        try:
            proc = subprocess.run(
                command,
                cwd=ROOT,
                input=prompt.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TeamError(f"{name} 超过 {timeout} 秒时限") from exc
        log = proc.stderr.decode("utf-8", errors="replace")
        if proc.returncode != 0 or not result.exists():
            error = next((s for s in reversed(log.splitlines()) if s.startswith("ERROR")), "")
            raise TeamError(f"{name} 的 Codex 调用失败，退出码 {proc.returncode}。{error[:240]}")
        # Check the CLI's own startup banner, never a model's self-description.
        header = log.split("\nsession id:", 1)[0]
        model = re.search(r"(?m)^model:[ \t]*(\S+)", header)
        actual = re.search(r"(?m)^sandbox:[ \t]*(\S+)", header)
        session = re.search(r"(?m)^session id:[ \t]*([a-zA-Z0-9-]+)", log)
        if not model or model[1] != MODEL or not session:
            raise TeamError(f"{name} 无法确认 {MODEL} 的会话，已停止")
        if not actual or actual[1] != sandbox:
            raise TeamError(f"{name} 启动权限与要求不符")
        try:
            answer = json.loads(result.read_text(encoding="utf-8-sig"))
        except (ValueError, UnicodeError) as exc:
            raise TeamError(f"{name} 没有返回有效 JSON") from exc
        return answer, {"model": model[1], "session_id": session[1], "sandbox": actual[1]}
