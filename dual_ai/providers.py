"""One text-only model turn per request, optionally with PNGs."""
import base64
from decimal import Decimal
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request


class StopRun(RuntimeError):
    """Expected failure that must stop the loop without another provider call."""


def money(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0 or number > 10000:
            raise ValueError
        return number
    except (ValueError, ArithmeticError):
        raise StopRun("Geldbeträge müssen positiv, endlich und höchstens 10000 USD sein.") from None


def count(value):
    if type(value) is not int or value < 0:
        raise StopRun("Ungültige Token-Nutzung vom Anbieter.")
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, key, payload, anthropic, timeout):
    headers = {"content-type": "application/json"}
    if anthropic:
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            return json.loads(response.read(4_000_001))
    except urllib.error.HTTPError as error:
        raise StopRun(f"Anbieter antwortete mit HTTP {error.code}. Keine automatische Wiederholung.") from None
    except (OSError, ValueError):
        raise StopRun("Anbieterantwort fehlgeschlagen oder unlesbar. Keine automatische Wiederholung.") from None


class Provider:
    def __init__(self, name, config, visual):
        self.name = name
        self.mode = config.get("mode", "api")
        self.model = config.get("model")
        self.timeout = config.get("timeout_seconds", 180)
        if type(self.timeout) is not int or not 1 <= self.timeout <= 600:
            raise StopRun(f"{name}: timeout_seconds muss zwischen 1 und 600 liegen.")
        if self.mode == "api":
            if not isinstance(self.model, str) or not self.model.strip():
                raise StopRun(f"{name}: API-Modell fehlt.")
            self.in_rate = money(config["input_usd_per_million"])
            self.out_rate = money(config["output_usd_per_million"])
            self.max_output = config.get("max_output_tokens", 4096)
            if type(self.max_output) is not int or not 64 <= self.max_output <= 32000:
                raise StopRun(f"{name}: max_output_tokens muss zwischen 64 und 32000 liegen.")
            env = "OPENAI_API_KEY" if name == "openai" else "ANTHROPIC_API_KEY"
            self.key = os.environ.get(env)
            if not self.key:
                raise StopRun(f"{env} fehlt.")
        elif self.mode == "cli":
            if visual and name == "anthropic":
                raise StopRun("Für PNG-Vergleiche Anthropic im API-Modus verwenden.")
            self.reserve = money(config["reserve_usd_per_call"])
            self.binary = shutil.which("codex" if name == "openai" else "claude")
            if not self.binary:
                raise StopRun(f"{name}: CLI nicht im PATH.")
        else:
            raise StopRun(f"{name}: mode muss api oder cli sein.")

    def rate(self, inputs, outputs):
        return (inputs * self.in_rate + outputs * self.out_rate) / Decimal(1_000_000)

    def estimate(self, prompt, images):
        if self.mode == "cli":
            return self.reserve
        # Pessimistic estimate for text, framing and vision. Not a provider price guarantee.
        image_tokens = sum(max(20_000, len(image) * 2) for _, image in images)
        return self.rate(len(prompt.encode()) + 2048 + image_tokens, self.max_output)

    def call(self, prompt, images):
        if self.mode == "cli":
            return self.cli(prompt, images)
        anth = self.name == "anthropic"
        blocks = [{"type": "text" if anth else "input_text", "text": prompt}]
        for _, image in images:
            data = base64.b64encode(image).decode()
            blocks.append(
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}
                if anth else
                {"type": "input_image", "image_url": "data:image/png;base64," + data, "detail": "low"}
            )
        messages = [{"role": "user", "content": blocks}]
        if anth:
            payload = {"model": self.model, "messages": messages, "max_tokens": self.max_output}
            url = "https://api.anthropic.com/v1/messages"
        else:
            payload = {"model": self.model, "input": messages, "max_output_tokens": self.max_output, "store": False}
            url = "https://api.openai.com/v1/responses"
        response = post(url, self.key, payload, anth, self.timeout)
        usage = response["usage"]
        inputs, outputs = count(usage["input_tokens"]), count(usage["output_tokens"])
        if anth:
            inputs += count(usage.get("cache_read_input_tokens", 0))
            inputs += count(usage.get("cache_creation_input_tokens", 0)) * 2
            texts = [e["text"] for e in response["content"] if e["type"] == "text"]
            complete = response.get("stop_reason") in {"end_turn", "stop_sequence"}
        else:
            texts = [e["text"] for i in response["output"] if i["type"] == "message"
                     for e in i["content"] if e["type"] == "output_text"]
            complete = response.get("status") == "completed"
        return "".join(texts), self.rate(inputs, outputs), complete

    def cli(self, prompt, images):
        with tempfile.TemporaryDirectory(prefix="dream-loop-provider-") as directory:
            cwd = Path(directory)
            if self.name == "openai":
                out = cwd / "response.txt"
                args = [self.binary, "--ask-for-approval", "never", "exec",
                        "--ignore-user-config", "--ignore-rules", "--ephemeral",
                        "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "hooks",
                        "--sandbox", "read-only", "--skip-git-repo-check",
                        "--output-last-message", str(out)]
                for label, image in images:
                    path = cwd / (label + ".png")
                    path.write_bytes(image)
                    args.extend(["--image", str(path)])
                ending = ["-"]
            else:
                args = [self.binary, "-p", "--output-format", "json", "--tools", "",
                        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                        "--restricted", "--no-session-persistence",
                        "--disallowedTools", "*",
                        "--disable-slash-commands", "--max-turns", "1",
                        "--max-budget-usd", str(self.reserve)]
                ending = []
            if self.model:
                args.extend(["--model", self.model])
            result = subprocess.run(args + ending, input=prompt, text=True, cwd=cwd,
                                    capture_output=True, timeout=self.timeout)
            if self.name == "openai":
                if result.returncode or not out.is_file():
                    raise StopRun("Codex CLI fehlgeschlagen. Keine automatische Wiederholung.")
                # Codex CLI does not expose a reliable dollar ceiling or billable amount.
                return out.read_text(), self.reserve, True
            response = json.loads(result.stdout)
            value = response.get("total_cost_usd")
            actual = Decimal(str(value)) if value is not None else self.reserve
            if not actual.is_finite() or actual < 0:
                raise StopRun("Claude CLI lieferte ungültige Kostendaten.")
            return response.get("result", ""), max(actual, self.reserve), not (
                result.returncode or response.get("is_error") or response.get("subtype") != "success"
            )
