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
MAX_PLAN_STEPS = 4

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
    "make the carpet blue",
    "make the wall red",
    "increase saturation",
    "increase brightness",
    "increase contrast",
    "rotate the image 90 degrees clockwise",
    "rotate the image 180 degrees",
    "flip the image horizontally",
    "make the image black and white",
    "blur the image slightly",
    "remove the selected object",
    "remove the cup",
    "erase the person",
    "remove the ink stain",
    "erase the text",
    "remove the watermark",
    "select the lamp",
    "select the person",
    "outline the car",
    "highlight the table",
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
FILL_ALIASES = {
    "background": "background",
    "bg": "background",
    "foreground": "foreground",
    "fg": "foreground",
    "white": "white",
    "transparent": "transparent",
    "transparency": "transparent",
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

def normalize_fill(value):
    key = str(value or "background").strip().lower().replace(" ", "_")
    if key in FILL_ALIASES:
        return FILL_ALIASES[key]
    raise ValueError(
        "remove_selection requires edit_params.fill to be one of background, foreground, white, or transparent."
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
    if op not in PARAM_SPECS and op not in {"rotate", "flip", "remove_selection", "remove_object", "select_object"}:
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
    elif op == "remove_selection":
        unknown_params = sorted(set(raw_params) - {"fill"})
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'remove_selection': {', '.join(unknown_params)}"
            )
        params = {"fill": normalize_fill(raw_params.get("fill", "background"))}
    elif op == "remove_object":
        unknown_params = sorted(set(raw_params) - {"target", "fill_prompt", "removal_type"})
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'remove_object': {', '.join(unknown_params)}"
            )
        target = str(raw_params.get("target", "")).strip()
        if not target:
            raise ValueError("remove_object requires edit_params.target describing the object to remove.")
        removal_type = str(raw_params.get("removal_type", "object")).strip().lower()
        if removal_type not in ("color", "object"):
            removal_type = "object"
        params = {
            "target": target,
            "fill_prompt": str(raw_params.get("fill_prompt", "clean background")).strip(),
            "removal_type": removal_type,
        }
    elif op == "select_object":
        unknown_params = sorted(set(raw_params) - {"target"})
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'select_object': {', '.join(unknown_params)}"
            )
        target = str(raw_params.get("target", "")).strip()
        if not target:
            raise ValueError("select_object requires edit_params.target describing the object to select.")
        params = {"target": target}
    elif op == "recolor":
        allowed = {
            "hue_shift", "saturation_change", "lightness_change",
            "red_adjustment", "yellow_adjustment", "target", "target_color",
        }
        unknown_params = sorted(set(raw_params) - allowed)
        if unknown_params:
            raise ValueError(
                f"Unsupported parameter(s) for 'recolor': {', '.join(unknown_params)}"
            )
        params = {}
        for name, (minimum, maximum, default) in PARAM_SPECS["recolor"].items():
            params[name] = normalize_unit_interval_param(
                raw_params.get(name, default), minimum, maximum
            )
        params["target"] = str(raw_params.get("target", "")).strip()
        params["target_color"] = str(raw_params.get("target_color", "")).strip()
        if params["target"] and not params["target_color"]:
            has_tone = any(
                params[key] != 0.0
                for key in (
                    "hue_shift", "saturation_change", "lightness_change",
                    "red_adjustment", "yellow_adjustment",
                )
            )
            if not has_tone:
                raise ValueError(
                    "Selective recolor requires edit_params.target_color or tone params."
                )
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

SELECT_OPS = {"select_object"}

def _default_verify_questions(steps):
    """Return sensible default verify questions based on the ops in the plan."""
    ops = [s.get("op", "") for s in steps]
    if all(op in SELECT_OPS for op in ops):
        referent = steps[0].get("edit_params", {}).get("target", "the object")
        return [
            f"Is the {referent} outlined with a visible selection (marching ants)?",
            "Are areas outside the selection unaffected?",
        ]
    return ["Is the requested change visibly applied to the image?"]

def normalize_supported_plan(plan, steps):
    verify_questions = string_list(plan.get("verify_questions"))
    if not verify_questions:
        verify_questions = _default_verify_questions(steps)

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

    plan = dict(plan)
    raw_params = plan.get("edit_params", {})
    if isinstance(raw_params, dict) and "steps" in raw_params:
        # Planner sometimes nests steps inside edit_params on retries.
        nested_steps = raw_params.get("steps")
        raw_params = {k: v for k, v in raw_params.items() if k != "steps"}
        plan["edit_params"] = raw_params
        if not plan.get("steps") and nested_steps:
            plan["steps"] = nested_steps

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
        if len(raw_steps) > MAX_PLAN_STEPS:
            raise ValueError(f"Multi-step plans are limited to {MAX_PLAN_STEPS} steps.")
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
- The executor currently accepts only these op values: "recolor", "brightness_contrast", "rotate", "flip", "grayscale", "blur", "remove_selection", "remove_object", "select_object", or "unsupported".
- If the request is outside the retrieved supported operations, return "op": "unsupported".
- Use "select_object" when the user explicitly wants to select, outline, highlight, or mark a specific object or region without removing or changing it (e.g. "select the lamp", "outline the person", "highlight the table"). Set edit_params.target to a short noun phrase. The selection is left active in GIMP (marching ants), ready for the user's next manual action.
- Use "remove_selection" only when the user explicitly refers to the selected object, selected area, current selection, or what they selected in GIMP.
- Use "remove_object" whenever the user asks to remove, erase, delete, or get rid of any specific visual element in the image — this includes objects (cup, person, car), materials (ink, paint, water), marks (stain, scratch, smudge), text (watermark, label, annotation), and color-specific occurrences (pink ink, red mark, blue dot). Set edit_params.target to a short noun phrase describing the thing to remove (e.g. "pink ink", "watermark", "cup") and edit_params.fill_prompt to describe the expected background after removal (e.g. "clean white paper", "wooden table surface").
- For remove_object, always set edit_params.removal_type to either "color" or "object":
  * "color" — the user wants to remove pixels of a specific color/substance spread across the image (e.g. "pink ink", "red paint", "blue marks", "green stain"). Use this when the target is a diffuse substance identified by color, not a discrete bounded object.
  * "object" — the user wants to remove a discrete physical object (e.g. "bottle", "cup", "inkwell", "stone", "person", "watermark", "logo", "ink bottle"). Use this even if the object has a color in its name (e.g. "pink inkwell" → removal_type="object").
- Do not use "remove_object" for global color changes or geometric transformations.
- If the user says "remove the X" or "erase the X" or "get rid of the X" where X is any noun phrase, always use "remove_object", never "unsupported".
- Use "recolor" for both global tone changes (warmer, cooler, more vivid) and selective object recoloring (e.g. "make the carpet blue", "change the sofa to green", "make the car red"). For selective recolor, set edit_params.target to the object or region (e.g. "carpet", "sofa", "wall") and edit_params.target_color to the requested color (e.g. "blue", "green", "red"). Leave hue/saturation params at 0.0 when target_color is set. Never mark selective recolor as "unsupported" — gpt-image-1.5 handles object-specific color changes without masks.
- When the user refers to "the selected object", "the selection", "the selected area", or "what I selected", treat it as a recolor (or other edit) targeting whatever was most recently selected. Set edit_params.target to "selected object" so the executor knows to use the active GIMP selection. This is fully supported.
- For global recolor only (no specific object named), omit edit_params.target and edit_params.target_color and use hue_shift / saturation_change / lightness_change instead.
- If the request contains multiple supported edits (e.g. "remove the lamp and make the image darker", "make the carpet blue and increase contrast"), do not mark it unsupported; return a multi-step plan.
- Do not invent GIMP procedures, operations, or parameters that are not described in the retrieved context.
- For "unsupported", explain why in "reason" and provide supported alternatives.
- For prompts with 2–4 supported edits, return a multi-step plan with "steps". The executor runs every step in order on the same image.
- Multi-step plans may contain at most {MAX_PLAN_STEPS} steps. Each step must use exactly one supported op with its own edit_params.
- Put "steps" only at the top level of the JSON object. Never put "steps" inside "edit_params".
- Step ordering: (1) remove_object / selective recolor first, (2) global tone edits (brightness_contrast, recolor, blur), (3) rotate/flip last.
- Example: "remove the lamp and make the image darker" → steps: [remove_object {{target:"lamp"}}, brightness_contrast {{brightness:-0.15}}].
- Example: "make the carpet blue and increase contrast" → steps: [recolor {{target:"carpet", target_color:"blue"}}, brightness_contrast {{contrast:0.2}}].
- Use a single-step plan when the prompt asks for only one edit.
- For single-step plans, either omit "steps" or include exactly one step. Never output an empty "steps" list.
- For multi-step plans, write verify_questions that cover every requested change (one question per major edit).
- For normal brightness/contrast retries, prefer small parameter adjustments such as 0.05, 0.1, or 0.2.
- Generate 2 or 3 yes/no verification questions using the verification guidance in the retrieved context.
- Verification questions should be specific to the requested edit and include preservation of unrelated/background content when relevant.
- For "select_object", ask whether the target object has a visible selection (marching ants) and whether nothing else was changed.
- For "unsupported", use an empty verify_questions list.
    

Instruction: {instruction}
{diagnosis_text}

Output ONLY a valid JSON object:
{{
  "op": "recolor" | "brightness_contrast" | "rotate" | "flip" | "grayscale" | "blur" | "remove_selection" | "remove_object" | "select_object" | "unsupported",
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
    "axis": "horizontal",
    "fill": "background",
    "target": "pink ink",
    "fill_prompt": "clean white paper",
    "removal_type": "color",
    "target_color": "blue"
  }},
  "steps": [
    {{
      "op": "remove_object",
      "referent": "the lamp",
      "edit_params": {{"target": "lamp", "fill_prompt": "clean background", "removal_type": "object"}}
    }},
    {{
      "op": "brightness_contrast",
      "edit_params": {{"brightness": -0.15, "contrast": 0.0}}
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
        max_tokens=900,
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
visible, and faithful to the instruction. If the instruction asked for multiple
edits, verify that every requested change is visible — not just the last one.

Evaluation rubric:
- Answer yes only when the requested change is visibly present.
- Fail if the edit changes important unrelated content or visibly damages the image.
- For multi-step edits, evaluate each requested change independently. A large change from an earlier step (e.g. recoloring an object) must not cause you to miss a later global tone change.
- For brightness/darkness questions after a recolor step: answer yes if the edited image is even moderately lighter or darker overall than the original. Subtle but visible shifts count as success.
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