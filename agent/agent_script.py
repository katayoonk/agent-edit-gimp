# agent_script.py — Planner + Critic, runs with system Python
import sys
import json
import base64
import os
import time
from openai import OpenAI
from dotenv import load_dotenv
from rag import retrieve_gimp_api_context

# Load .env file from project root
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

api_key = os.environ.get("OPENAI_API_KEY", "")
if not api_key or api_key == "your-key-here":
    raise RuntimeError("OPENAI_API_KEY is not set. Add it to the project .env file.")

client = OpenAI(api_key=api_key)

TRANSIENT_STATUS_CODES = {408, 409, 429, 500, 502, 503, 504}

def is_retryable_openai_error(exc):
    status_code = getattr(exc, "status_code", None)
    if status_code in TRANSIENT_STATUS_CODES:
        return True

    name = exc.__class__.__name__.lower()
    return any(
        marker in name
        for marker in ("connection", "internalserver", "rate", "timeout")
    )

def create_chat_completion_with_retries(label, **kwargs):
    max_attempts = int(os.environ.get("OPENAI_MAX_RETRIES", "3"))
    base_delay = float(os.environ.get("OPENAI_RETRY_BASE_SECONDS", "1.0"))

    for attempt in range(1, max_attempts + 1):
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as exc:
            if attempt == max_attempts or not is_retryable_openai_error(exc):
                raise

            delay = base_delay * (2 ** (attempt - 1))
            print(
                f"[{label}] OpenAI error on attempt {attempt}/{max_attempts}: "
                f"{exc}. Retrying in {delay:.1f}s...",
                file=sys.stderr,
            )
            time.sleep(delay)

def parse_json_response(raw):
    raw = raw.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model did not return valid JSON: {raw}") from exc

SUPPORTED_ALTERNATIVES = [
    "make the image warmer",
    "make the image cooler",
    "increase saturation",
    "increase brightness",
    "increase contrast",
    "rotate the image 90 degrees clockwise",
    "rotate the image 180 degrees",
    "flip the image horizontally",
    "make the image black and white",
    "blur the image slightly",
]

PARAM_SPECS = {
    "recolor": {
        "hue_shift": (-60.0, 60.0, 0.0),
        "saturation_change": (-100.0, 100.0, 0.0),
        "lightness_change": (-100.0, 100.0, 0.0),
        "red_adjustment": (-60.0, 60.0, 0.0),
        "yellow_adjustment": (-60.0, 60.0, 0.0),
    },
    "brightness_contrast": {
        "brightness": (-1.0, 1.0, 0.0),
        "contrast": (-1.0, 1.0, 0.0),
    },
    "grayscale": {},
    "blur": {
        "radius": (0.0, 50.0, 3.0),
    },
}
ROTATION_ALIASES = {
    "90_cw": "90_cw",
    "clockwise": "90_cw",
    "right": "90_cw",
    "90_clockwise": "90_cw",
    "90_ccw": "90_ccw",
    "counterclockwise": "90_ccw",
    "counter-clockwise": "90_ccw",
    "anticlockwise": "90_ccw",
    "left": "90_ccw",
    "90_counterclockwise": "90_ccw",
    "180": "180",
    "upside_down": "180",
    "upside-down": "180",
}
FLIP_ALIASES = {
    "horizontal": "horizontal",
    "horizontally": "horizontal",
    "left_right": "horizontal",
    "left-right": "horizontal",
    "mirror": "horizontal",
    "mirrored": "horizontal",
    "vertical": "vertical",
    "vertically": "vertical",
    "top_bottom": "vertical",
    "top-bottom": "vertical",
    "up_down": "vertical",
    "up-down": "vertical",
}

def clamp_number(value, minimum, maximum):
    return max(minimum, min(maximum, float(value)))

def normalize_unit_interval_param(value, minimum, maximum):
    number = float(value)
    if minimum == -1.0 and maximum == 1.0 and abs(number) > 1.0:
        number /= 100.0
    return clamp_number(number, minimum, maximum)

def string_list(value):
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]

def normalize_rotation(value):
    key = str(value).strip().lower().replace(" ", "_")
    if key in ROTATION_ALIASES:
        return ROTATION_ALIASES[key]
    raise ValueError(
        "rotate requires edit_params.rotation to be one of 90_cw, 90_ccw, or 180."
    )

def normalize_flip_axis(value):
    key = str(value).strip().lower().replace(" ", "_")
    if key in FLIP_ALIASES:
        return FLIP_ALIASES[key]
    raise ValueError(
        "flip requires edit_params.axis to be one of horizontal or vertical."
    )

def unsupported_plan(reason):
    return {
        "op": "unsupported",
        "referent": "",
        "cot": "",
        "reason": reason,
        "supported_alternatives": SUPPORTED_ALTERNATIVES,
        "edit_params": {},
        "steps": [],
        "verify_questions": [],
    }

def validate_step(plan):
    op = str(plan.get("op", "")).strip()
    if op not in PARAM_SPECS and op not in {"rotate", "flip"}:
        raise ValueError(f"Operation '{op or 'unknown'}' is not supported by the current executor.")

    raw_params = plan.get("edit_params", {})
    if not isinstance(raw_params, dict):
        raise ValueError(f"edit_params for '{op}' must be a JSON object.")

    if op == "rotate":
        unknown_params = sorted(set(raw_params) - {"rotation"})
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'rotate': {', '.join(unknown_params)}"
            )
        params = {"rotation": normalize_rotation(raw_params.get("rotation", ""))}
    elif op == "flip":
        unknown_params = sorted(set(raw_params) - {"axis"})
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'flip': {', '.join(unknown_params)}"
            )
        params = {"axis": normalize_flip_axis(raw_params.get("axis", ""))}
    else:
        allowed_params = PARAM_SPECS[op]
        unknown_params = sorted(set(raw_params) - set(allowed_params))
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for '{op}': {', '.join(unknown_params)}"
            )

        params = {}
        for name, (minimum, maximum, default) in allowed_params.items():
            params[name] = normalize_unit_interval_param(
                raw_params.get(name, default), minimum, maximum
            )

    return {
        "op": op,
        "referent": str(plan.get("referent", "")),
        "cot": str(plan.get("cot", "")),
        "edit_params": params,
    }

def normalize_supported_plan(plan, steps):
    verify_questions = string_list(plan.get("verify_questions"))
    if not verify_questions:
        raise ValueError("Supported plans require verification questions.")

    first_step = steps[0]
    return {
        "op": first_step["op"],
        "referent": str(plan.get("referent", first_step.get("referent", ""))),
        "cot": str(plan.get("cot", "")),
        "reason": "",
        "supported_alternatives": [],
        "edit_params": first_step["edit_params"],
        "steps": steps,
        "verify_questions": verify_questions[:3],
    }

def validate_plan(plan):
    if not isinstance(plan, dict):
        raise ValueError("Planner output must be a JSON object.")

    op = str(plan.get("op", "")).strip()
    if op == "unsupported":
        reason = str(
            plan.get(
                "reason",
                "This request is outside the currently supported edit operations.",
            )
        )
        alternatives = string_list(plan.get("supported_alternatives")) or SUPPORTED_ALTERNATIVES
        normalized = unsupported_plan(reason)
        normalized["supported_alternatives"] = alternatives
        return normalized

    raw_steps = plan.get("steps")
    if raw_steps is not None:
        if not isinstance(raw_steps, list):
            raise ValueError("steps must be a list when provided.")
        if len(raw_steps) > 2:
            raise ValueError("Multi-step plans are limited to two steps.")
        if raw_steps:
            steps = [validate_step(step) for step in raw_steps]
            return normalize_supported_plan(plan, steps)

    step = validate_step(plan)
    return normalize_supported_plan(plan, [step])

def image_to_base64(filepath):
    with open(filepath, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

def call_planner(image_path, instruction, prev_diagnosis=None):
    image_b64 = image_to_base64(image_path)
    diagnosis_text = ""
    if prev_diagnosis:
        diagnosis_text = f"\nPrevious attempt failed. Diagnosis: {prev_diagnosis}\nAdjust your plan accordingly."
    rag_query = f"{instruction}\n{prev_diagnosis or ''}"
    gimp_api_context = retrieve_gimp_api_context(rag_query)

    prompt = f"""You are an image editing planner.
You will receive an image and a natural language editing instruction.
Output a structured JSON plan for editing the image using GIMP.

GIMP API CONTEXT:
{gimp_api_context}

PLANNING RULES:
- Use the GIMP API CONTEXT as the source of truth for supported operations, parameters, ranges, and safety notes.
- Choose only operations explicitly marked as "Supported operation" in the retrieved context.
- The executor currently accepts only these op values: "recolor", "brightness_contrast", "rotate", "flip", "grayscale", "blur", or "unsupported".
- If the request is outside the retrieved supported operations, return "op": "unsupported".
- If the request contains two supported edits, do not mark it unsupported; return a multi-step plan.
- Do not invent GIMP procedures, operations, or parameters that are not described in the retrieved context.
- For "unsupported", explain why in "reason" and provide supported alternatives.
- For a prompt that asks for two supported edits, return a multi-step plan with "steps". The executor can run up to two supported steps in sequence.
- Multi-step plans may contain at most two steps, and each step must use one supported op.
- Use a single-step plan when the prompt asks for only one edit.
- For single-step plans, either omit "steps" or include exactly one step. Never output an empty "steps" list.
- For normal brightness/contrast retries, prefer small parameter adjustments such as 0.05, 0.1, or 0.2.
- Generate 2 or 3 yes/no verification questions using the verification guidance in the retrieved context.
- Verification questions should be specific to the requested edit and include preservation of unrelated/background content when relevant.
- For "unsupported", use an empty verify_questions list.
    

Instruction: {instruction}
{diagnosis_text}

Output ONLY a valid JSON object:
{{
  "op": "recolor" | "brightness_contrast" | "rotate" | "flip" | "grayscale" | "blur" | "unsupported",
  "referent": "the object to edit",
  "cot": "your reasoning",
  "reason": "required only when op is unsupported",
  "supported_alternatives": ["short supported prompt examples, required only when op is unsupported"],
  "edit_params": {{
    "hue_shift": 30.0,
    "saturation_change": 0.0,
    "lightness_change": 0.0,
    "red_adjustment": 0.0,
    "yellow_adjustment": 0.0,
    "brightness": 0.0,
    "contrast": 0.2,
    "radius": 3.0,
    "rotation": "90_cw",
    "axis": "horizontal"
  }},
  "steps": [
    {{
      "op": "flip",
      "edit_params": {{"axis": "horizontal"}}
    }},
    {{
      "op": "blur",
      "edit_params": {{"radius": 3.0}}
    }}
  ],
  "verify_questions": [
    "specific yes/no question about whether the requested edit succeeded",
    "specific yes/no question about preservation or quality"
  ]
}}
Output ONLY the JSON, no other text."""

    response = create_chat_completion_with_retries(
        "PLANNER",
        model="gpt-4o",
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {
                    "url": f"data:image/png;base64,{image_b64}"}},
                {"type": "text", "text": prompt}
            ]
        }],
        max_tokens=500,
        timeout=60,
    )
    raw = response.choices[0].message.content.strip()
    return validate_plan(parse_json_response(raw))

def call_critic(original_path, edited_path, instruction, verify_questions):
    original_b64 = image_to_base64(original_path)
    edited_b64 = image_to_base64(edited_path)
    questions_text = "\n".join([f"- {q}" for q in verify_questions])

    prompt = f"""You are an image editing critic.
Original instruction: "{instruction}"

Compare the original image and edited image. Judge whether the edit is useful,
visible, and faithful to the instruction.

Evaluation rubric:
- Answer yes only when the requested change is visibly present.
- Fail if the edit changes important unrelated content or visibly damages the image.
- For background/preservation questions, ignore tiny compression or lighting differences, but fail visible color casts, major brightness shifts, or obvious artifacts.
- For recolor edits, check both the intended color/tone change and preservation of white or near-white background areas when relevant.
- For brightness/contrast edits, check that the image is not severely overexposed, underexposed, or flattened.
- For contrast edits, do not fail merely because the image becomes slightly darker or lighter; fail only for severe clipping, unreadability, artifacts, or an obvious hue/color cast.
- If a question is ambiguous, answer based on the dominant visible effect.

Answer EACH of these exact questions with yes or no, 
using the exact question text as the JSON key:
{questions_text}

Output ONLY valid JSON:
{{
  "passed": true or false,
  "answers": {{
    "<exact question 1 text>": "yes or no",
    "<exact question 2 text>": "yes or no"
  }},
  "diagnosis": "if any answer is no, describe what visibly went wrong and suggest a concrete parameter adjustment when possible" 
}}
passed must be true only if ALL answers are yes.
Output ONLY the JSON, no other text."""

    response = create_chat_completion_with_retries(
        "CRITIC",
        model="gpt-4o",
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {
                    "url": f"data:image/png;base64,{original_b64}"}},
                {"type": "image_url", "image_url": {
                    "url": f"data:image/png;base64,{edited_b64}"}},
                {"type": "text", "text": prompt}
            ]
        }],
        max_tokens=300,
        timeout=60,
    )
    raw = response.choices[0].message.content.strip()
    return parse_json_response(raw)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: agent_script.py plan|critic ...")

    mode = sys.argv[1]

    if mode == "plan":
        if len(sys.argv) < 4:
            raise SystemExit("Usage: agent_script.py plan <image_path> <instruction> [prev_diagnosis]")
        image_path = sys.argv[2]
        instruction = sys.argv[3]
        prev_diagnosis = sys.argv[4] if len(sys.argv) > 4 else None
        result = call_planner(image_path, instruction, prev_diagnosis)
        print(json.dumps(result))

    elif mode == "critic":
        if len(sys.argv) < 6:
            raise SystemExit("Usage: agent_script.py critic <original_path> <edited_path> <instruction> <verify_questions_json>")
        original_path = sys.argv[2]
        edited_path = sys.argv[3]
        instruction = sys.argv[4]
        verify_questions = json.loads(sys.argv[5])
        result = call_critic(original_path, edited_path,
                           instruction, verify_questions)
        print(json.dumps(result))

    else:
        raise SystemExit(f"Unknown mode: {mode}")