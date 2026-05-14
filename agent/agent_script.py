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

IMPORTANT RECOLOR CONVENTIONS:
- hue_shift is used by the executor as warmth/coolness strength, not literal hue rotation
- POSITIVE hue_shift adds warmer red/yellow balance while preserving white paper/background
- NEGATIVE hue_shift adds cooler blue/cyan balance while preserving white paper/background
- For making an image WARMER: use POSITIVE hue_shift between +20 and +60
- For making an image COOLER: use NEGATIVE hue_shift between -20 and -60
- Prefer small saturation/lightness changes; do not recolor white or near-white background areas
- If a previous attempt tinted the background, reduce the absolute hue_shift and keep saturation_change and lightness_change at 0.0
- "op" must be ONLY "recolor" or "brightness_contrast"; never invent other op types
- Use "brightness_contrast" for prompts about brightening, darkening, or contrast
    

Instruction: {instruction}
{diagnosis_text}

Output ONLY a valid JSON object:
{{
  "op": "recolor" | "brightness_contrast",
  "referent": "the object to edit",
  "cot": "your reasoning",
  "edit_params": {{
    "hue_shift": 30.0,
    "saturation_change": 0.0,
    "lightness_change": 0.0,
    "red_adjustment": 0.0,
    "yellow_adjustment": 0.0,
    "brightness": 0.0,
    "contrast": 0.0
  }},
  "verify_questions": [
    "yes/no question about whether edit succeeded",
    "yes/no question about background preservation"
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
    return parse_json_response(raw)

def call_critic(original_path, edited_path, instruction, verify_questions):
    original_b64 = image_to_base64(original_path)
    edited_b64 = image_to_base64(edited_path)
    questions_text = "\n".join([f"- {q}" for q in verify_questions])

    prompt = f"""You are an image editing critic.
Original instruction: "{instruction}"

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
  "diagnosis": "if any answer is no, what specifically went wrong and what parameter to change" 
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