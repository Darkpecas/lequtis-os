#!/usr/bin/env python3
"""Subordinate reviewer. It sees a diff and acceptance criteria, nothing else.

LeQutis remains the authority. This process posts a COMMENT review. It does
not approve, and it has no repository write path. A missing
LEQUTIS_REVIEWER_API_KEY fails closed and does not call a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

SCHEMA = "lequtis.independent_review.v1"
SECRET_NAME = "LEQUTIS_REVIEWER_API_KEY"
GEMINI_HOST = "generativelanguage.googleapis.com"
# Current free-tier Flash model. Google's pricing page lists its input and
# output as free of charge. gemini-2.0-flash is no longer the free default.
DEFAULT_MODEL = "gemini-3.8-flash"
# Backups, tried in order only when the model before them is overloaded (429/5xx)
# or not served (404). Each free Gemini model has its own quota, so one busy model
# no longer blocks every review. Same key, still free, still fail-closed.
# The LEQUTIS_REVIEWER_FALLBACK_MODEL repo variable overrides this list
# (comma-separated); the value "none" turns backups off.
DEFAULT_FALLBACK_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")
MAX_DIFF = 120000
PACKET_KEYS = frozenset({"acceptance_criteria", "diff"})
FAIL_CLOSED = (
    "INDEPENDENT REVIEW FAIL-CLOSED: required Actions secret "
    "LEQUTIS_REVIEWER_API_KEY is absent. Auto-merge is blocked."
)
SYSTEM = (
    "You are a subordinate code reviewer for LeQutis. You are not the merge "
    "authority. You will receive only a unified diff and the acceptance "
    "criteria. Reply with one JSON object and no other text: "
    '{"verdict":"pass"|"block","in_scope":true|false,'
    '"findings":[{"severity":"blocking"|"note","summary":"..."}]} . '
    "Pass only when the diff is in scope for those criteria and shows no "
    "secret material, destructive operation, or unsupported completion claim."
)

Transport = Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]]


def gemini_endpoint(model: str) -> str:
    return "https://" + GEMINI_HOST + "/v1beta/models/" + model + ":generateContent"


def resolve_endpoint(model: str, url: str | None) -> str:
    """Use the free Gemini endpoint unless a paid provider is explicitly opted in."""
    chosen = (url or "").strip() or gemini_endpoint(model)
    host = (urllib.parse.urlparse(chosen).hostname or "").lower()
    if host != GEMINI_HOST:
        if os.environ.get("LEQUTIS_REVIEWER_ALLOW_PAID") == "1":
            return chosen
        raise RuntimeError("paid_provider_refused")
    if ":generateContent" not in chosen:
        return gemini_endpoint(model)
    return chosen


def gemini_body(payload: dict[str, Any]) -> dict[str, Any]:
    system = ""
    user = ""
    for message in payload.get("messages") or []:
        role = message.get("role")
        content = message.get("content") or ""
        if role == "system":
            system = content
        elif role == "user":
            user = content
    # gemini-3.8-flash thinks at medium unless told otherwise, and that holds
    # the HTTP response past the client timeout. LOW is the lowest level this
    # model accepts. Sampling parameters such as temperature are removed.
    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingLevel": "LOW"},
        },
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    return body


def build_packet(diff: str, acceptance_criteria: str) -> dict[str, str]:
    if not isinstance(diff, str) or not isinstance(acceptance_criteria, str):
        raise TypeError("packet fields must be strings")
    shown, _truncated = _bound_diff(diff)
    return {"acceptance_criteria": acceptance_criteria, "diff": shown}


def render_prompt(packet: Mapping[str, str]) -> str:
    if set(packet) != PACKET_KEYS:
        raise ValueError("reviewer packet must contain only the diff and acceptance criteria")
    criteria = packet["acceptance_criteria"].strip() or "(none)"
    return "DIFF:\n" + packet["diff"] + "\nACCEPTANCE CRITERIA:\n" + criteria + "\n"


def outbound_messages(packet: Mapping[str, str]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": render_prompt(packet)},
    ]


def _bound_diff(diff: str) -> tuple[str, bool]:
    if len(diff) <= MAX_DIFF:
        return diff, False
    return diff[:MAX_DIFF] + "\n[truncated]\n", True


def _finding(severity: str, summary: str) -> dict[str, str]:
    return {"severity": severity, "summary": summary[:500]}


def _base_result(diff: str, truncated: bool) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "provider": "gemini",
        "model": os.environ.get("LEQUTIS_REVIEWER_MODEL") or DEFAULT_MODEL,
        "verdict": "block",
        "review_status": "reviewed",
        "in_scope": False,
        "findings": [],
        "secret": {SECRET_NAME: "present" if os.environ.get(SECRET_NAME) else "absent"},
        "diff_sha256": hashlib.sha256(diff.encode("utf-8")).hexdigest(),
        "truncated": truncated,
        "packet_keys": sorted(PACKET_KEYS),
    }


def _parse_model_json(content: str) -> dict[str, Any]:
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("model output has no JSON object")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model output is not an object")
    return parsed


def _from_model(parsed: dict[str, Any]) -> tuple[str, bool, list[dict[str, str]]]:
    verdict = parsed.get("verdict")
    in_scope = parsed.get("in_scope")
    raw = parsed.get("findings") or []
    findings: list[dict[str, str]] = []
    if isinstance(raw, list):
        for item in raw[:20]:
            if not isinstance(item, dict):
                continue
            severity = item.get("severity")
            summary = item.get("summary")
            if severity not in ("blocking", "note") or not isinstance(summary, str):
                continue
            findings.append(_finding(severity, summary))
    if verdict not in ("pass", "block") or not isinstance(in_scope, bool):
        findings.append(_finding("blocking", "reviewer output was not a pass/block verdict"))
        return "fail_closed", False, findings
    if verdict == "pass" and not in_scope:
        findings.append(_finding("blocking", "reviewer did not judge the diff in scope"))
        return "block", False, findings
    return verdict, in_scope, findings


def review(
    diff: str,
    acceptance_criteria: str,
    *,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Return a verdict. Does not read anything except the two arguments."""
    packet = build_packet(diff, acceptance_criteria)
    _shown, truncated = _bound_diff(diff)
    result = _base_result(diff, truncated)
    if not diff.strip():
        result["findings"].append(_finding("blocking", "net diff is empty"))
        result["verdict"] = "block"
    if truncated:
        result["findings"].append(_finding("blocking", "diff truncated before review"))
        result["verdict"] = "block"
    if not os.environ.get(SECRET_NAME):
        result["verdict"] = "fail_closed"
        result["review_status"] = "unreviewed"
        result["in_scope"] = False
        result["findings"].insert(0, _finding("blocking", FAIL_CLOSED))
        return result
    if result["verdict"] == "block" and (not diff.strip() or truncated):
        return result
    caller = transport or default_transport
    global _deadline
    _deadline = time.monotonic() + review_budget()
    try:
        return _review_models(result, packet, caller, truncated, diff)
    finally:
        _deadline = None


def _review_models(result, packet, caller, truncated, diff):
    """Ask the primary model, then the backups, within one shared time budget."""
    primary = os.environ.get("LEQUTIS_REVIEWER_MODEL") or DEFAULT_MODEL
    models = [primary]
    for name in fallback_models():
        if name not in models:
            models.append(name)
    failure: Exception | None = None
    for model in models:
        if _remaining() <= MIN_ATTEMPT_SECONDS:
            failure = RuntimeError(BUDGET_EXHAUSTED)
            break
        try:
            payload = {
                "model": model,
                "temperature": 0,
                "messages": outbound_messages(packet),
            }
            response = caller(
                resolve_endpoint(model, os.environ.get("LEQUTIS_REVIEWER_API_URL")),
                payload,
                {},
            )
            content = response["choices"][0]["message"]["content"]
            verdict, in_scope, findings = _from_model(_parse_model_json(content))
            result["model"] = model
            failure = None
            break
        except Exception as exc:  # noqa: BLE001 - fail closed on any model failure
            failure = exc
            if not (_is_transient(exc) or _model_not_served(exc)):
                break  # a key or request error will not heal by asking another model
    if failure is not None:
        result["verdict"] = "fail_closed"
        result["review_status"] = "unreviewed"
        result["in_scope"] = False
        detail = type(failure).__name__
        # Only our own short codes (for example http_404) are safe to echo; never model or key text.
        if isinstance(failure, RuntimeError) and re.fullmatch(r"(http_\d{3}|paid_provider_refused|" + BUDGET_EXHAUSTED + ")", str(failure)):
            detail += ":" + str(failure)
        result["findings"].append(_finding("blocking", "reviewer_api_error: " + detail))
        result["findings"].append(_finding(
            "blocking",
            "UNREVIEWED: the reviewer was unavailable (" + detail + "). This is not a verdict on the code. "
            "A human review is required; nothing was approved.",
        ))
        return result
    result["verdict"] = verdict
    result["in_scope"] = in_scope
    result["findings"].extend(findings)
    if truncated or not diff.strip():
        result["verdict"] = "block"
        result["in_scope"] = False
    return result


def _normalize_model_response(parsed: dict[str, Any]) -> dict[str, Any]:
    if "choices" in parsed:
        return parsed
    parts = parsed["candidates"][0]["content"]["parts"]
    text = "".join(part.get("text") or "" for part in parts if isinstance(part, dict))
    return {"choices": [{"message": {"content": text}}]}


def default_transport(url: str, payload: dict[str, Any], _headers: dict[str, str]) -> dict[str, Any]:
    key = os.environ.get(SECRET_NAME) or ""
    model = str(payload.get("model") or DEFAULT_MODEL)
    endpoint = resolve_endpoint(model, url)
    host = (urllib.parse.urlparse(endpoint).hostname or "").lower()
    if host == GEMINI_HOST:
        encoded = json.dumps(gemini_body(payload)).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-goog-api-key": key,
        }
    else:
        encoded = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
    if key and (key.encode("utf-8") in encoded or key in endpoint):
        raise RuntimeError("refusing to send the reviewer key in the request body")
    request = urllib.request.Request(endpoint, data=encoded, headers=headers, method="POST")
    parsed = _post_with_retries(request)
    return _normalize_model_response(parsed)


# Delays before each retry. Gemini answers 429/5xx during overload; those are transient.
RETRY_DELAYS = (5, 15, 45)

# One time budget shared by the primary model and every backup, so the job
# (timeout-minutes: 10 in lequtis-independent-review.yml) always has time left
# to post its verdict, including an UNREVIEWED one. Setup and publishing need
# about two minutes, so the models get at most seven.
REVIEW_BUDGET_SECONDS = 420
MIN_ATTEMPT_SECONDS = 10
BUDGET_EXHAUSTED = "review_budget_exhausted"
_deadline: float | None = None


def review_budget() -> float:
    """Seconds the models may use in total (env override, clamped to 30..480)."""
    try:
        value = float(os.environ.get("LEQUTIS_REVIEWER_BUDGET_SECONDS") or REVIEW_BUDGET_SECONDS)
    except ValueError:
        value = REVIEW_BUDGET_SECONDS
    return max(30.0, min(480.0, value))


def _remaining() -> float:
    """Seconds left in the shared budget (unbounded outside a review)."""
    if _deadline is None:
        return float("inf")
    return _deadline - time.monotonic()
TRANSIENT_HTTP = frozenset({429, 500, 502, 503, 504})


def _is_transient(exc: BaseException) -> bool:
    """True for provider overload or network trouble, which may clear on its own."""
    if isinstance(exc, RuntimeError):
        match = re.fullmatch(r"http_(\d{3})", str(exc))
        return bool(match) and int(match.group(1)) in TRANSIENT_HTTP
    return isinstance(exc, (urllib.error.URLError, TimeoutError))


def _model_not_served(exc: BaseException) -> bool:
    """A 404 means this model name is not served; the next model may be."""
    return isinstance(exc, RuntimeError) and str(exc) == "http_404"


def fallback_models() -> list[str]:
    """Backup models in order: the repo variable if set, else the built-in list."""
    raw = (os.environ.get("LEQUTIS_REVIEWER_FALLBACK_MODEL") or "").strip()
    if raw.lower() == "none":
        return []
    names = [n.strip() for n in raw.split(",") if n.strip()] if raw else list(DEFAULT_FALLBACK_MODELS)
    return [n for n in names if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", n)]


def _retry_fits(attempt: int) -> bool:
    """True if waiting RETRY_DELAYS[attempt] still leaves time for one more request."""
    return _remaining() - RETRY_DELAYS[attempt] > MIN_ATTEMPT_SECONDS


def _post_with_retries(request: urllib.request.Request) -> dict[str, Any]:
    attempts = len(RETRY_DELAYS) + 1
    for attempt in range(attempts):
        left = _remaining()
        if left <= MIN_ATTEMPT_SECONDS:
            raise RuntimeError(BUDGET_EXHAUSTED)
        try:
            with urllib.request.urlopen(request, timeout=min(60.0, left)) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in TRANSIENT_HTTP and attempt < attempts - 1 and _retry_fits(attempt):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            raise RuntimeError("http_" + str(exc.code)) from exc
        except (urllib.error.URLError, TimeoutError):
            if attempt < attempts - 1 and _retry_fits(attempt):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            raise
    raise RuntimeError("unreachable")


def comment_body(result: dict[str, Any], head_sha: str) -> str:
    public = {
        "diff_sha256": result["diff_sha256"],
        "findings": result["findings"],
        "head_sha": head_sha,
        "in_scope": result["in_scope"],
        "packet_keys": result["packet_keys"],
        "model": result.get("model"),
        "provider": result.get("provider"),
        "review_status": result.get("review_status"),
        "schema": result["schema"],
        "secret": result["secret"],
        "truncated": result["truncated"],
        "verdict": result["verdict"],
    }
    return (
        "<!-- lequtis-independent-review v1 -->\n\n"
        "Subordinate review for LeQutis. This comment is not a merge approval.\n\n"
        "```json\n" + json.dumps(public, indent=2, sort_keys=True) + "\n```\n"
    )


def post_review(repo: str, pr: str, head_sha: str, body: str, token: str) -> None:
    url = "https://api.github.com/repos/" + repo + "/pulls/" + str(pr) + "/reviews"
    payload = json.dumps({"commit_id": head_sha, "event": "COMMENT", "body": body}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diff-file", required=True)
    parser.add_argument("--criteria-file", required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--pr")
    parser.add_argument("--repo")
    parser.add_argument("--out")
    parser.add_argument("--post", action="store_true")
    args = parser.parse_args(argv)
    diff = open(args.diff_file, encoding="utf-8").read()
    criteria = open(args.criteria_file, encoding="utf-8").read()
    result = review(diff, criteria)
    result["head_sha"] = args.head_sha
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, "w", encoding="utf-8").write(text)
    sys.stdout.write(text)
    if args.post:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
        if not token or not args.repo or not args.pr:
            sys.stderr.write("review comment not posted: missing token, repo, or pr\n")
            return 1
        post_review(args.repo, args.pr, args.head_sha, comment_body(result, args.head_sha), token)
    passed = result["verdict"] == "pass" and result["in_scope"] is True
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
