"""Step 4 gate: prove LiteLLM + DeepSeek + Runner work before we build the agent.

Two turns, and deliberately none of the demo machinery:

    turn 1 (text)  -> TLS/egress to api.deepseek.com, DEEPSEEK_API_KEY, model id
    turn 2 (tool)  -> the model emits a tool call that ADK executes and feeds
                      back; the whole demo depends on this working

No Petstore, no credential service, no OpenAPI toolset -- if this fails, the
fault is the model pipe, not our code.

Run:
    .\\.venv\\Scripts\\python.exe smoke_llm.py

Prints SMOKE_OK on success and SMOKE_FAILED (exit 1) otherwise. The key is read
from .env and is never printed or written to the logs.
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from dataclasses import dataclass, field

from dotenv import load_dotenv

# .env first (DEEPSEEK_API_KEY, PYTHONUTF8), then the SSL repair. This machine's
# SSL_CERT_FILE points at D:\anaconda\Library\ssl\cacert.pem, which does not
# exist, so every httpx request (ADK, LiteLLM) fails with FileNotFoundError
# unless env_setup.apply() runs before any client is built. See env_setup.py.
load_dotenv()

from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes(verbose=True)

import litellm  # noqa: E402
from google.adk.agents import LlmAgent  # noqa: E402
from google.adk.models.lite_llm import LiteLlm  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.adk.tools.function_tool import FunctionTool  # noqa: E402
from google.genai import types  # noqa: E402

APP_NAME = "adk_credential_agent"
USER_ID = "demo-user"
MODEL = "deepseek/deepseek-chat"
TIMEOUT_SECONDS = 60.0

# LiteLLM prints request/response debug dumps by default; a single turn should
# not fill the console with raw payloads.
litellm.suppress_debug_info = True


class _LogCollector(logging.Handler):
    """Captures log messages so we can assert the secret never appears."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.messages.append(record.getMessage())
        except Exception:  # noqa: BLE001 - a broken record must not kill the run
            pass


def add(a: int, b: int) -> int:
    """Add two integers.

    Args:
        a: The first integer.
        b: The second integer.

    Returns:
        The sum of a and b.
    """
    return a + b


@dataclass
class TurnResult:
    """What one turn produced, for the gate assertions below."""

    final_text: str = ""
    tool_calls: list[str] = field(default_factory=list)
    tool_responses: list[str] = field(default_factory=list)


async def run_turn(agent: LlmAgent, prompt: str) -> TurnResult:
    """Runs one turn for `agent` and collects text, tool calls and tool results."""
    session_service = InMemorySessionService()
    session_id = uuid.uuid4().hex[:8]
    await session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session_id
    )

    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)

    result = TurnResult()
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session_id,
        new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
    ):
        for call in event.get_function_calls():
            result.tool_calls.append(call.name)
        for response in event.get_function_responses():
            result.tool_responses.append(f"{response.name} -> {response.response}")
        if event.is_final_response() and event.content and event.content.parts:
            chunks = [part.text for part in event.content.parts if part.text]
            if chunks:
                result.final_text = "".join(chunks).strip()
    return result


def explain(exc: BaseException) -> str:
    """Turns the exception into the fix a human needs, not a bare traceback."""
    status = getattr(exc, "status_code", None)
    if status == 401:
        return "401 - DeepSeek rejected the API key (check DEEPSEEK_API_KEY)"
    if status == 402:
        return "402 - insufficient DeepSeek balance for this account"
    if status == 429:
        return "429 - rate limited by DeepSeek; retry shortly"
    if status == 400:
        return f"400 - bad request, usually the model id ({MODEL}): {exc}"
    if isinstance(exc, FileNotFoundError):
        return (
            "FileNotFoundError - env_setup.apply() did not run before the httpx "
            f"client was built: {exc}"
        )
    name = type(exc).__name__
    if "SSL" in name or "Certificate" in str(exc):
        return f"{name} - TLS/CA problem reaching api.deepseek.com: {exc}"
    if "Connection" in name or "Timeout" in name:
        return f"{name} - could not reach api.deepseek.com (egress/proxy?): {exc}"
    return f"{name}: {exc}"


async def main() -> int:
    print("=" * 68)
    print("ADK + LiteLLM + DeepSeek :: smoke test (Step 4)")
    print("=" * 68)

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        print("FAIL DEEPSEEK_API_KEY is not set (put it in .env)")
        print("SMOKE_FAILED")
        return 1
    print(f"model      : {MODEL}")
    print(f"key        : present ({len(api_key)} chars, value hidden)")

    collector = _LogCollector()
    logging.getLogger().addHandler(collector)
    logging.getLogger().setLevel(logging.INFO)

    chat_agent = LlmAgent(
        name="smoke_chat",
        model=LiteLlm(model=MODEL),
        instruction=(
            "You are a terse test harness. Follow the user's formatting "
            "instruction exactly and add no commentary."
        ),
    )
    tool_agent = LlmAgent(
        name="smoke_tools",
        model=LiteLlm(model=MODEL),
        instruction=(
            "You must call the add tool for every arithmetic question. "
            "Never compute the result yourself."
        ),
        tools=[FunctionTool(add)],
    )

    try:
        turn1 = await asyncio.wait_for(
            run_turn(chat_agent, "Reply with exactly: PONG"),
            timeout=TIMEOUT_SECONDS,
        )
        print("-" * 68)
        print(f"turn 1 (text)  reply: {turn1.final_text!r}")

        turn2 = await asyncio.wait_for(
            run_turn(tool_agent, "What is 17 + 25? Use the add tool."),
            timeout=TIMEOUT_SECONDS,
        )
        print(f"turn 2 (tool)  calls: {turn2.tool_calls}")
        print(f"turn 2 (tool) results: {turn2.tool_responses}")
        print(f"turn 2 (tool)  reply: {turn2.final_text!r}")
    except Exception as exc:  # noqa: BLE001 - report, never leak the key
        print("-" * 68)
        print(f"FAIL {explain(exc)}")
        print("SMOKE_FAILED")
        return 1
    finally:
        logging.getLogger().removeHandler(collector)

    # ------------------------------------------------------------ assertions
    problems: list[str] = []
    if "pong" not in turn1.final_text.lower():
        problems.append(f"turn 1 did not answer PONG: {turn1.final_text!r}")
    if "add" not in turn2.tool_calls:
        problems.append(f"turn 2 never called the add tool: {turn2.tool_calls}")
    if not any("42" in response for response in turn2.tool_responses):
        problems.append(f"turn 2 tool result missing 42: {turn2.tool_responses}")

    logged = "\n".join(collector.messages)
    if api_key in logged:
        problems.append("the API key appeared in the logs")
    if api_key in turn1.final_text or api_key in turn2.final_text:
        problems.append("the API key appeared in a model reply")

    print("-" * 68)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print("SMOKE_FAILED")
        return 1

    print("text turn OK, tool turn OK, key never logged")
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
