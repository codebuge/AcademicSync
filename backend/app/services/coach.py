"""
AI Academic Coach: narrates pre-computed numbers. It never produces one.

The blast radius of "the LLM said something numerically wrong" is contained
to this file by a post-hoc validation gate: every numeric token in the
model's reply must trace back to a number in the input payload, or the reply
is rejected. On a second failure the endpoint fails closed and returns the
structured recommendations with no prose at all (rule.md section 7).
"""
import json
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Set, TypedDict

from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on deployment image
    ANTHROPIC_AVAILABLE = False

COACH_MODEL = "claude-sonnet-5"
COACH_MAX_TOKENS = 700

# Tolerance for matching a number in the reply against one in the payload.
# Generous enough to allow sensible rounding (0.1234 -> "0.12"), tight enough
# that a fabricated figure can't slip through as a rounding artifact.
ROUNDING_TOLERANCE = 0.005

COACH_SYSTEM_PROMPT = """You are narrating pre-computed academic statistics for a student.
You will receive a JSON payload of numbers already calculated by a
deterministic system. Your ONLY job is to phrase these numbers as
encouraging, specific, second-person advice.

Rules:
- Every number in your response MUST appear, verbatim or simply rounded,
  in the input JSON. Do not calculate, estimate, or infer any new number.
- Use digit form for all numbers (e.g. "0.12", "85%"), never spelled out.
- Do not mention other students or make comparisons to anyone but the
  student's own past performance or their stated goal.
- If the input indicates a goal is not achievable, say so plainly and
  suggest revising the target -- do not soften this into false hope.

Respond with a JSON object of the form {"advice": ["sentence", "sentence"]}
containing 2 to 4 short sentences. Output nothing outside that JSON object."""

# Numbers any reply may use without them appearing in the payload: they carry
# no claim about the student's record.
UNIVERSALLY_ALLOWED = {0.0, 1.0, 2.0, 3.0, 4.0}

_NUMBER_IN_TEXT = re.compile(r"-?\d+(?:\.\d+)?")


class CoachAdvice(TypedDict):
    advice: List[str]
    source_validated: bool
    reason: Optional[str]


def collect_numbers(payload: Any) -> Set[float]:
    """
    Every number anywhere in the payload, including inside nested dicts and
    lists, plus the 2dp/1dp/0dp roundings of each so a reply that rounds for
    readability still validates.

    Booleans are skipped — Python treats True as 1, and letting that through
    would silently authorise the digit "1" in the reply.
    """
    found: Set[float] = set()

    def walk(node: Any) -> None:
        if isinstance(node, bool) or node is None:
            return
        if isinstance(node, (int, float)):
            value = float(node)
            found.add(value)
            found.add(round(value, 2))
            found.add(round(value, 1))
            found.add(float(round(value)))
            # Grade points and deltas are commonly narrated as percentages.
            found.add(round(value * 100, 2))
            return
        if isinstance(node, dict):
            for item in node.values():
                walk(item)
            return
        if isinstance(node, (list, tuple, set)):
            for item in node:
                walk(item)

    walk(payload)
    return found | UNIVERSALLY_ALLOWED


def extract_numbers(text: str) -> List[float]:
    """Every numeric token in the text, in order of appearance."""
    values: List[float] = []
    for token in _NUMBER_IN_TEXT.findall(text or ""):
        try:
            values.append(float(token))
        except ValueError:
            continue
    return values


def find_unsupported_numbers(text: str, allowed: Iterable[float]) -> List[float]:
    """
    Numbers in `text` that don't trace back to `allowed`.

    An empty result means every figure in the reply came from the engine.
    This is the gate: a non-empty result rejects the reply outright rather
    than showing the student a number no function produced.
    """
    allowed_set = set(allowed)
    unsupported: List[float] = []
    for value in extract_numbers(text):
        if any(abs(value - candidate) <= ROUNDING_TOLERANCE for candidate in allowed_set):
            continue
        unsupported.append(value)
    return unsupported


def build_payload(
    recommendations: List[Dict[str, Any]],
    scenarios: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    The entire factual content of the prompt, assembled server-side from the
    requesting student's own data.

    Nothing here comes from the client, so a caller cannot smuggle another
    student's numbers into the prompt (architecture.md section 5).
    """
    payload: Dict[str, Any] = {
        "recommendations": [
            {
                "course_name": r.get("course_name"),
                "priority_rank": r.get("priority_rank"),
                "credit_hours": r.get("credit_hours"),
                "current_letter_grade": r.get("current_letter_grade"),
                "current_grade_points": r.get("current_grade_points"),
                "points_needed_for_goal": r.get("points_needed_for_goal"),
                "gpa_delta_if_improved": r.get("gpa_delta_if_improved"),
            }
            for r in recommendations
        ]
    }
    if scenarios is not None:
        payload["goal"] = {
            "target_gpa": scenarios.get("target_gpa"),
            "current_gpa": scenarios.get("current_gpa"),
            "remaining_credit_hours": scenarios.get("remaining_credit_hours"),
            "has_remaining_courses": scenarios.get("has_remaining_courses"),
            "best_case": scenarios.get("best_case"),
            "expected_case": scenarios.get("expected_case"),
            "worst_case": scenarios.get("worst_case"),
        }
    return payload


def _parse_advice(raw_text: str) -> List[str]:
    """
    Pulls the advice list out of the model's reply.

    Tolerates a fenced code block around the JSON. Returns [] if the reply
    isn't the requested shape — the caller treats that as a failed attempt,
    same as a validation failure.
    """
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return []

    if isinstance(parsed, dict):
        advice = parsed.get("advice")
    elif isinstance(parsed, list):
        advice = parsed
    else:
        return []

    if not isinstance(advice, list):
        return []
    return [str(line).strip() for line in advice if str(line).strip()]


def _call_model(client: Any, payload: Dict[str, Any], correction: Optional[str] = None) -> str:
    user_content = json.dumps(payload, default=str)
    if correction:
        user_content = (
            user_content
            + "\n\nYour previous response was rejected: "
            + correction
            + "\nRewrite it using ONLY numbers present in the JSON above."
        )

    response = client.messages.create(
        model=COACH_MODEL,
        max_tokens=COACH_MAX_TOKENS,
        system=COACH_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )
    parts = []
    for block in response.content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)


def generate_advice(
    recommendations: List[Dict[str, Any]],
    scenarios: Optional[Dict[str, Any]] = None,
    client: Any = None,
) -> CoachAdvice:
    """
    Narrates the supplied numbers, validating every figure in the reply
    against the input payload.

    Fails closed — returns {"advice": [], "source_validated": False} with a
    reason, and never partial or unvalidated prose, when:
      - the Anthropic SDK isn't installed or no API key is configured,
      - the API call raises,
      - the reply isn't the requested JSON shape, or
      - the reply still contains an unsupported number after one correction
        retry.

    The caller is expected to render the structured recommendations in that
    case, so the student always sees the real numbers — just without prose.
    """
    payload = build_payload(recommendations, scenarios)
    allowed = collect_numbers(payload)

    if client is None:
        if not ANTHROPIC_AVAILABLE:
            return CoachAdvice(advice=[], source_validated=False,
                               reason="coach_unavailable: anthropic SDK not installed")
        api_key = getattr(settings, "ANTHROPIC_API_KEY", None)
        if not api_key:
            return CoachAdvice(advice=[], source_validated=False,
                               reason="coach_unavailable: ANTHROPIC_API_KEY not configured")
        client = anthropic.Anthropic(api_key=api_key)

    correction: Optional[str] = None
    last_reason = "coach_unavailable: no response"

    # One attempt, then one correction retry, then fail closed.
    for attempt in range(2):
        try:
            raw = _call_model(client, payload, correction)
        except Exception as exc:
            logger.warning("Coach model call failed on attempt %s: %s", attempt + 1, exc)
            return CoachAdvice(advice=[], source_validated=False,
                               reason="coach_unavailable: model call failed")

        advice = _parse_advice(raw)
        if not advice:
            last_reason = "validation_failed: response was not the requested JSON shape"
            correction = "the response was not valid JSON of the form {\"advice\": [...]}"
            continue

        unsupported = find_unsupported_numbers(" ".join(advice), allowed)
        if not unsupported:
            return CoachAdvice(advice=advice, source_validated=True, reason=None)

        logger.warning(
            "Coach response rejected on attempt %s; unsupported numbers: %s",
            attempt + 1, unsupported,
        )
        last_reason = (
            "validation_failed: response contained numbers absent from the payload: "
            + ", ".join(str(n) for n in unsupported)
        )
        correction = (
            "it contained these numbers that are not in the payload: "
            + ", ".join(str(n) for n in unsupported)
        )

    return CoachAdvice(advice=[], source_validated=False, reason=last_reason)
