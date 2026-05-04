# agent_script.py — Planner + Critic, runs with system Python
import sys
import json
import base64
import os
from openai import OpenAI
from dotenv import load_dotenv

# Load .env file from project root
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

api_key = os.environ.get("OPENAI_API_KEY", "")
if not api_key or api_key == "your-key-here":
    raise RuntimeError("OPENAI_API_KEY is not set. Add it to the project .env file.")

client = OpenAI(api_key=api_key)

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

    prompt = f"""You are an image editing planner.
You will receive an image and a natural language editing instruction.
Output a structured JSON plan for editing the image using GIMP.

IMPORTANT RECOLOR CONVENTIONS:
- hue_shift is used by the executor as warmth/coolness strength, not literal hue rotation
- POSITIVE hue_shift adds warmer red/yellow balance while preserving white paper/background
- NEGATIVE hue_shift adds cooler blue/cyan balance while preserving white paper/background
- For making an image WARMER: use POSITIVE hue_shift between +20 and +60
- For making an image COOLER: use NEGATIVE hue_shift between -20 and -60
- Prefer small saturation/lightness changes; do not recolor white or near-white background areas
- "op" must be ONLY "recolor" because the current GIMP executor only supports recoloring
    

Instruction: {instruction}
{diagnosis_text}

Output ONLY a valid JSON object:
{{
  "op": "recolor",
  "referent": "the object to edit",
  "cot": "your reasoning",
  "edit_params": {{
    "hue_shift": 30.0,
    "saturation_change": 0.0,
    "lightness_change": 0.0,
    "red_adjustment": 0.0,
    "yellow_adjustment": 0.0
  }},
  "verify_questions": [
    "yes/no question about whether edit succeeded",
    "yes/no question about background preservation"
  ]
}}
Output ONLY the JSON, no other text."""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {
                    "url": f"data:image/png;base64,{image_b64}"}},
                {"type": "text", "text": prompt}
            ]
        }],
        max_tokens=500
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

    response = client.chat.completions.create(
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
        max_tokens=300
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