import base64
import json
import re

from qa.agent.browser import BrowserSession
from qa.models import Category, Severity


def _schema(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


STR = {"type": "string"}

TOOLS: list[dict] = [
    {"name": "navigate", "description": "Go to a URL on the target site.", "input_schema": _schema(url=STR)},
    {"name": "click", "description": "Click the element with this ref from the latest snapshot.",
     "input_schema": _schema(ref=STR)},
    {"name": "type", "description": "Replace the contents of a text field (by ref) with text.",
     "input_schema": _schema(ref=STR, text=STR)},
    {"name": "select", "description": "Choose an option (by value or label) in a select element (by ref).",
     "input_schema": _schema(ref=STR, value=STR)},
    {"name": "press", "description": "Press a keyboard key, e.g. Enter, Tab, Escape.", "input_schema": _schema(key=STR)},
    {"name": "reload", "description": "Reload the current page, as the browser's reload button does.",
     "input_schema": _schema()},
    {"name": "screenshot", "description": "Take a screenshot when visual layout matters.", "input_schema": _schema()},
    {"name": "report_finding", "description": "Report one bug you observed. Quote page text as evidence.",
     "input_schema": _schema(
         title=STR,
         category={"type": "string", "enum": [c.value for c in Category]},
         severity={"type": "string", "enum": [s.value for s in Severity]},
         flow=STR, expected=STR, actual=STR, url=STR,
         repro_steps={"type": "array", "items": STR},
         evidence=STR,
     )},
    {"name": "finish", "description": "Call when every flow has been tested.", "input_schema": _schema(summary=STR)},
]
STEP = {"type": "integer"}
PLAN_TOOLS: list[dict] = [
    {"name": "step_passed", "description": "The plan step's expected result is on the page. Say what you observed.",
     "input_schema": _schema(step=STEP, observed=STR)},
    {"name": "step_failed", "description": "The page does not match the plan step's expected result. Say what you "
     "observed and quote page text as evidence. This reports a finding.",
     "input_schema": _schema(
         step=STEP, observed=STR, evidence=STR, title=STR,
         category={"type": "string", "enum": [c.value for c in Category]},
         severity={"type": "string", "enum": [s.value for s in Severity]},
     )},
]
for _t in TOOLS + PLAN_TOOLS:
    _t["strict"] = True

BROWSER_ACTIONS = {"navigate", "click", "type", "select", "press", "reload"}
FINDING_TOOLS = {"report_finding", "step_failed"}


CLOSING_TAG = re.compile(r"</(\s*page_snapshot)", re.IGNORECASE)


def wrap_untrusted(text: str) -> str:
    return f'<page_snapshot untrusted="true">\n{CLOSING_TAG.sub(r"<\\/\1", text)}\n</page_snapshot>'


def _text(value) -> dict:
    return {"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}


def execute_tool(name: str, args: dict, session: BrowserSession) -> tuple[list[dict], bytes | None]:
    """Run a browser tool. Returns tool_result content blocks and an optional PNG."""
    if name == "screenshot":
        png = session.screenshot()
        image = {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": base64.b64encode(png).decode()}}
        return [image], png
    if name not in BROWSER_ACTIONS:
        raise ValueError(f"unknown tool {name}")
    result = getattr(session, name)(**args)
    outcome = {"ok": result["ok"], "error": result["error"]}  # the URL is page-controlled: only inside the wrapper
    return [_text(outcome), _text(wrap_untrusted(session.snapshot().text))], None
