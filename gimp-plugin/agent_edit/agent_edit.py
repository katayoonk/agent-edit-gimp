#!/usr/bin/env python3
import gi
gi.require_version('Gimp', '3.0')
gi.require_version('GimpUi', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gimp, GimpUi, Gtk, GLib, Gio
import sys
import os
import json
import subprocess
import tempfile

# ---- LOAD ENV -----------------------------------------------
MARKER_FILES = (".agentdit_root", ".agentedit_root")

def path_has_marker(path):
    return any(os.path.exists(os.path.join(path, marker)) for marker in MARKER_FILES)

def search_parents(start):
    current = os.path.abspath(start)
    if os.path.isfile(current):
        current = os.path.dirname(current)

    while True:
        if path_has_marker(current):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent

def search_tree_for_marker(start, max_depth=5):
    """Bounded fallback for plugin installs that hide the original repo path."""
    start = os.path.abspath(start)
    if not os.path.isdir(start):
        return None

    root_depth = start.rstrip(os.sep).count(os.sep)
    skip_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules"}

    for current, dirs, _files in os.walk(start):
        depth = current.rstrip(os.sep).count(os.sep) - root_depth
        if depth > max_depth:
            dirs[:] = []
            continue

        dirs[:] = [d for d in dirs if d not in skip_dirs]
        if path_has_marker(current):
            return current

    return None

def find_project_root():
    """Find the repo root containing the AgentEdit marker file."""
    env_root = os.environ.get("PROJECT_DIR")
    if env_root and path_has_marker(env_root):
        print(f"[ENV] Found project root from PROJECT_DIR: {env_root}")
        return os.path.abspath(env_root)

    plugin_path = os.path.abspath(__file__)
    real_plugin_path = os.path.realpath(plugin_path)
    search_starts = [
        plugin_path,
        real_plugin_path,
        os.getcwd(),
    ]

    for start in search_starts:
        root = search_parents(start)
        if root:
            print(f"[ENV] Found project root: {root}")
            return root

    # Last resort: look under Documents. This handles copied plugin installs
    # where the loaded plugin path no longer points back to the repo.
    documents = os.path.expanduser("~/Documents")
    root = search_tree_for_marker(documents)
    if root:
        print(f"[ENV] Found project root by scanning Documents: {root}")
        return root

    return None

def load_env(root):
    if root:
        env_path = os.path.join(root, ".env")
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        os.environ[key.strip()] = val.strip().strip("\"'")
            print(f"[ENV] Loaded .env from: {env_path}")
        else:
            print(f"[ENV] No .env found at: {env_path}")
    else:
        print("[ENV] Could not find project root (.agentdit_root marker)")

PROJECT_ROOT = find_project_root()
load_env(PROJECT_ROOT)


# ---- PATHS --------------------------------------------------
def get_default_python():
    import shutil
    for candidate in ["python3.11", "python3", "python"]:
        path = shutil.which(candidate)
        if path:
            return path
    return sys.executable

def resolve_project_dir():
    env_root = os.environ.get("PROJECT_DIR")
    if env_root and path_has_marker(env_root):
        return os.path.abspath(env_root)
    if env_root:
        print(f"[ENV] Ignoring PROJECT_DIR without marker: {env_root}")
    if PROJECT_ROOT:
        return PROJECT_ROOT
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROJECT_DIR   = resolve_project_dir()
PYTHON        = os.environ.get("PYTHON_PATH", get_default_python())
AGENT_SCRIPT  = os.path.join(PROJECT_DIR, "agent", "agent_script.py")
ORIGINAL_PATH = os.path.join(PROJECT_DIR, "results", "outputs", "original.png")
EDITED_PATH   = os.path.join(PROJECT_DIR, "results", "outputs", "edited.png")

# DEBUG - put it HERE, after paths are defined
with open(os.path.join(tempfile.gettempdir(), "agentdit_debug.txt"), "w") as dbg:
    dbg.write(f"__file__ = {__file__}\n")
    dbg.write(f"realpath(__file__) = {os.path.realpath(__file__)}\n")
    dbg.write(f"PROJECT_DIR = {PROJECT_DIR}\n")
    dbg.write(f"PYTHON = {PYTHON}\n")
    dbg.write(f"ENV PROJECT_DIR = {os.environ.get('PROJECT_DIR', 'NOT SET')}\n")
    dbg.write(f"AGENT_SCRIPT = {AGENT_SCRIPT}\n")

os.makedirs(os.path.dirname(ORIGINAL_PATH), exist_ok=True)

# ---- HELPERS ------------------------------------------------
def save_image(image, path):
    f = Gio.File.new_for_path(path)
    Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, image, f)

def parse_subprocess_json(result, name):
    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    if result.returncode != 0:
        raise RuntimeError(stderr or f"{name} exited with code {result.returncode}")
    if not stdout:
        raise RuntimeError(f"{name} produced no JSON output. stderr: {stderr}")

    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{name} returned invalid JSON: {stdout}") from exc

def run_pdb_procedure(name, properties):
    pdb = Gimp.get_pdb()
    proc = pdb.lookup_procedure(name)
    if not proc:
        return False

    try:
        config = proc.create_config()
        for key, value in properties.items():
            config.set_property(key, value)
        proc.run(config)
        return True
    except Exception as exc:
        print(f"[EXECUTOR] {name} failed: {exc}")
        return False

def apply_color_balance(layer, strength):
    amount = max(-100.0, min(100.0, strength))
    applied = False

    # Positive cyan-red adds red; negative yellow-blue adds yellow. Avoid
    # highlights so white or near-white paper does not pick up a color cast.
    for transfer_mode, scale in ((0, 0.85), (1, 0.65)):
        applied = run_pdb_procedure('gimp-drawable-color-balance', {
            'drawable': layer,
            'transfer-mode': transfer_mode,
            'cyan-red': amount * scale,
            'magenta-green': 0.0,
            'yellow-blue': -amount * scale,
        }) or applied

    if applied:
        print("[EXECUTOR] Applied gimp-drawable-color-balance")
    return applied

def midpoint_curve(amount):
    amount = max(-80.0, min(80.0, amount))
    curve = []
    for value in range(256):
        # Keep black and white stable, with the largest change in midtones.
        weight = 1.0 - abs((value / 255.0) * 2.0 - 1.0)
        curve.append(min(255, max(0, int(round(value + amount * weight)))))
    return curve

def apply_curve(layer, channel, amount):
    return run_pdb_procedure('gimp-curves-explicit', {
        'drawable': layer,
        'channel': channel,
        'num-controlpts': 256,
        'control-pts': midpoint_curve(amount),
    })

def apply_warmth(layer, hue_shift, red_adj, yellow_adj):
    strength = hue_shift + red_adj + yellow_adj
    if strength == 0.0:
        return

    print(f"[EXECUTOR] Applying warmth strength={strength}")
    if apply_color_balance(layer, strength):
        return

    # Fallback: warm/cool the ink-heavy midtones while keeping white paper white.
    red_ok = apply_curve(layer, 1, strength * 1.2)    # RED
    blue_ok = apply_curve(layer, 3, -strength * 1.2)  # BLUE
    if red_ok or blue_ok:
        print("[EXECUTOR] Applied fallback curves")
    else:
        print("[EXECUTOR] No warmth operation was applied")

def clamp(value, minimum=-100.0, maximum=100.0):
    return max(minimum, min(maximum, value))

def normalize_unit_interval(value):
    number = float(value)
    if abs(number) > 1.0:
        number /= 100.0
    return clamp(number, -1.0, 1.0)

def rotation_type(value):
    candidates = {
        "90_cw": ("DEGREES90", "ROTATE_DEGREES90", "GIMP_ROTATE_DEGREES90"),
        "180": ("DEGREES180", "ROTATE_DEGREES180", "GIMP_ROTATE_DEGREES180"),
        "90_ccw": ("DEGREES270", "ROTATE_DEGREES270", "GIMP_ROTATE_DEGREES270"),
    }
    for name in candidates.get(value, ()):
        if hasattr(Gimp.RotationType, name):
            return getattr(Gimp.RotationType, name)
    return None

def orientation_type(value):
    candidates = {
        "horizontal": ("HORIZONTAL", "ORIENTATION_HORIZONTAL", "GIMP_ORIENTATION_HORIZONTAL"),
        "vertical": ("VERTICAL", "ORIENTATION_VERTICAL", "GIMP_ORIENTATION_VERTICAL"),
    }
    for name in candidates.get(value, ()):
        if hasattr(Gimp.OrientationType, name):
            return getattr(Gimp.OrientationType, name)
    return None

def desaturate_mode():
    if not hasattr(Gimp, "DesaturateMode"):
        return 1  # LUMA in older GIMP enum ordering.
    for name in ("LUMA", "LUMINANCE", "DESATURATE_LUMA", "GIMP_DESATURATE_LUMA"):
        if hasattr(Gimp.DesaturateMode, name):
            return getattr(Gimp.DesaturateMode, name)
    return 1

def layer_mode_replace():
    if not hasattr(Gimp, "LayerMode"):
        return None
    for name in ("REPLACE", "LAYER_MODE_REPLACE", "GIMP_LAYER_MODE_REPLACE", "NORMAL"):
        if hasattr(Gimp.LayerMode, name):
            return getattr(Gimp.LayerMode, name)
    return None

def apply_image_rotate(image, rotation):
    rotate_type = rotation_type(rotation)
    if rotate_type is not None:
        try:
            image.rotate(rotate_type)
            print(f"[EXECUTOR] Applied image.rotate({rotation})")
            return True
        except Exception as exc:
            print(f"[EXECUTOR] image.rotate failed: {exc}")

    if rotate_type is None:
        print(f"[EXECUTOR] Unknown rotation type: {rotation}")
        return False

    return run_pdb_procedure('gimp-image-rotate', {
        'image': image,
        'rotate-type': rotate_type,
    })

def apply_image_flip(image, axis):
    flip_type = orientation_type(axis)
    if flip_type is not None:
        try:
            image.flip(flip_type)
            print(f"[EXECUTOR] Applied image.flip({axis})")
            return True
        except Exception as exc:
            print(f"[EXECUTOR] image.flip failed: {exc}")

    if flip_type is None:
        print(f"[EXECUTOR] Unknown flip axis: {axis}")
        return False

    return run_pdb_procedure('gimp-image-flip', {
        'image': image,
        'flip-type': flip_type,
    })

def apply_grayscale(layer):
    mode = desaturate_mode()
    try:
        layer.desaturate(mode)
        print("[EXECUTOR] Applied layer.desaturate")
        return True
    except Exception as exc:
        print(f"[EXECUTOR] layer.desaturate failed: {exc}")

    return run_pdb_procedure('gimp-drawable-desaturate', {
        'drawable': layer,
        'desaturate-mode': mode,
    })

def apply_drawable_filter(layer, operation_name, display_name, properties):
    if not hasattr(Gimp, "DrawableFilter"):
        print("[EXECUTOR] Gimp.DrawableFilter is not available")
        return False

    try:
        drawable_filter = Gimp.DrawableFilter.new(layer, operation_name, display_name)
        replace_mode = layer_mode_replace()
        if replace_mode is not None:
            drawable_filter.set_blend_mode(replace_mode)
        drawable_filter.set_opacity(1.0)

        config = drawable_filter.get_config()
        for key, value in properties.items():
            config.set_property(key, value)

        drawable_filter.update()
        layer.merge_filter(drawable_filter)
        print(f"[EXECUTOR] Applied {operation_name}")
        return True
    except Exception as exc:
        print(f"[EXECUTOR] {operation_name} failed: {exc}")
        return False

def apply_blur(layer, radius):
    amount = clamp(float(radius), 0.0, 50.0)
    return apply_drawable_filter(layer, "gegl:gaussian-blur", "AgentEdit Blur", {
        "std-dev-x": amount,
        "std-dev-y": amount,
    })

def call_planner(image_path, instruction, prev_diagnosis=None):
    if not os.path.exists(AGENT_SCRIPT):
        raise FileNotFoundError(f"Agent script not found: {AGENT_SCRIPT}")

    args = [PYTHON, AGENT_SCRIPT, "plan", image_path, instruction]
    if prev_diagnosis:
        args.append(prev_diagnosis)
    env = os.environ.copy()  # already has OPENAI_API_KEY loaded from .env
    result = subprocess.run(args, capture_output=True, text=True, env=env)
    print(f"[PLANNER stdout]: {result.stdout}")
    print(f"[PLANNER stderr]: {result.stderr}")
    return parse_subprocess_json(result, "Planner")

def call_critic(original_path, edited_path, instruction, verify_questions):
    if not os.path.exists(AGENT_SCRIPT):
        raise FileNotFoundError(f"Agent script not found: {AGENT_SCRIPT}")

    args = [PYTHON, AGENT_SCRIPT, "critic",
            original_path, edited_path, instruction,
            json.dumps(verify_questions)]
    env = os.environ.copy()
    result = subprocess.run(args, capture_output=True, text=True, env=env)
    print(f"[CRITIC stdout]: {result.stdout}")
    print(f"[CRITIC stderr]: {result.stderr}")
    return parse_subprocess_json(result, "Critic")

def execute_plan(plan, image):
    layers = image.get_selected_layers()
    if not layers:
        print("[EXECUTOR] No layers found")
        return False
    layer = layers[0]

    steps = plan.get("steps")
    if steps:
        if not isinstance(steps, list):
            print("[EXECUTOR] Invalid steps: expected list")
            return False
        for index, step in enumerate(steps, start=1):
            print(f"[EXECUTOR] ---- Step {index}/{len(steps)} ----")
            if not execute_step(step, image, layer):
                return False
        Gimp.displays_flush()
        return True

    return execute_step(plan, image, layer)

def execute_step(plan, image, layer):
    op = plan.get("op", "recolor")
    params = plan.get("edit_params", {})

    if op == "recolor":
        hue_shift    = float(params.get("hue_shift", 0.0))
        saturation   = float(params.get("saturation_change", 0.0))
        lightness    = float(params.get("lightness_change", 0.0))
        red_adj      = float(params.get("red_adjustment", 0.0))
        yellow_adj   = float(params.get("yellow_adjustment", 0.0))

        print(f"[EXECUTOR] hue={hue_shift} sat={saturation} "
              f"light={lightness} red={red_adj} yellow={yellow_adj}")

        apply_warmth(layer, hue_shift, red_adj, yellow_adj)

        if saturation != 0.0 or lightness != 0.0:
            run_pdb_procedure('gimp-drawable-hue-saturation', {
                'drawable': layer,
                'hue-range': 0,  # ALL
                'hue-offset': 0.0,
                'lightness': lightness,
                'saturation': saturation,
                'overlap': 0.0,
            })

        return True

    elif op == "remove":
        print("[EXECUTOR] Unsupported op: remove. Current plugin supports recolor and brightness_contrast.")
        return False

    elif op == "brightness_contrast":
        brightness = normalize_unit_interval(params.get("brightness", 0.0))
        contrast = normalize_unit_interval(params.get("contrast", 0.0))
        print(f"[EXECUTOR] brightness={brightness} contrast={contrast}")
        ok = run_pdb_procedure('gimp-drawable-brightness-contrast', {
            'drawable': layer,
            'brightness': brightness,
            'contrast': contrast,
        })
        if not ok:
            print("[EXECUTOR] Brightness/contrast operation failed")
            return False

        return True

    elif op == "rotate":
        rotation = str(params.get("rotation", "")).strip()
        print(f"[EXECUTOR] rotation={rotation}")
        ok = apply_image_rotate(image, rotation)
        if not ok:
            print("[EXECUTOR] Rotate operation failed")
            return False

        return True

    elif op == "flip":
        axis = str(params.get("axis", "")).strip()
        print(f"[EXECUTOR] axis={axis}")
        ok = apply_image_flip(image, axis)
        if not ok:
            print("[EXECUTOR] Flip operation failed")
            return False

        return True

    elif op == "grayscale":
        print("[EXECUTOR] grayscale")
        ok = apply_grayscale(layer)
        if not ok:
            print("[EXECUTOR] Grayscale operation failed")
            return False

        return True

    elif op == "blur":
        radius = clamp(float(params.get("radius", 3.0)), 0.0, 50.0)
        print(f"[EXECUTOR] blur radius={radius}")
        ok = apply_blur(layer, radius)
        if not ok:
            print("[EXECUTOR] Blur operation failed")
            return False

        return True

    print(f"[EXECUTOR] Unknown op: {op}")
    return False

# ---- PLUGIN CLASS ----
class AgentEditPlugin(Gimp.PlugIn):

    def do_query_procedures(self):
        return ['agent-edit-run']

    def do_set_i18n(self, name):
        return False

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(
            self, name,
            Gimp.PDBProcType.PLUGIN,
            self.run, None
        )
        procedure.set_menu_label("Agent Edit")
        procedure.add_menu_path('<Image>/Filters/Agent')
        procedure.set_documentation(
            "AI Agent Image Editor",
            "Edit images using natural language instructions",
            name
        )
        procedure.set_attribution("Your Team", "Your Team", "2026")
        return procedure

    def run(self, procedure, run_mode, image, drawables, config, run_data):
        GimpUi.init('agent-edit')

        dialog = GimpUi.Dialog(
            title="Agent Edit",
            role="agent-edit",
            use_header_bar=True
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Run", Gtk.ResponseType.OK)

        box = dialog.get_content_area()

        label = Gtk.Label(label="Enter instruction:")
        label.set_margin_top(10)
        label.set_margin_start(10)
        box.pack_start(label, False, False, 5)

        entry = Gtk.Entry()
        entry.set_placeholder_text("e.g. make the image warmer")
        entry.set_width_chars(40)
        entry.set_margin_start(10)
        entry.set_margin_end(10)
        box.pack_start(entry, False, False, 5)

        status = Gtk.Label(label="Ready.")
        status.set_margin_bottom(10)
        box.pack_start(status, False, False, 5)

        def on_response(dlg, response_id):
            if response_id == Gtk.ResponseType.OK:
                instruction = entry.get_text().strip()
                if not instruction:
                    status.set_text("Please enter an instruction.")
                    return

                print(f"\n[AGENT] Starting: '{instruction}'")
                status.set_text("Saving original image...")
                save_image(image, ORIGINAL_PATH)

                prev_diagnosis = None
                MAX_ITERATIONS = 3

                current_path = ORIGINAL_PATH  # starts with original

                for iteration in range(MAX_ITERATIONS):
                    print(f"\n[AGENT] ---- Iteration {iteration+1} ----")

                    # 1. Planner
                    status.set_text(f"Iteration {iteration+1} — Planning...")
                    try:
                        plan = call_planner(
                            current_path, instruction, prev_diagnosis)
                        print(f"[PLANNER] {json.dumps(plan, indent=2)}")
                    except Exception as e:
                        status.set_text(f"Planner error: {e}")
                        print(f"[PLANNER ERROR] {e}")
                        break

                    if plan.get("op") == "unsupported":
                        reason = plan.get(
                            "reason",
                            "This request is outside the currently supported edit operations."
                        )
                        alternatives = plan.get("supported_alternatives", [])
                        print(f"[AGENT] Unsupported request: {reason}")
                        if alternatives:
                            print(f"[AGENT] Supported alternatives: {alternatives}")
                        status.set_text(f"Unsupported: {reason}")
                        break

                    # 2. Executor
                    status.set_text(f"Iteration {iteration+1} — Executing...")
                    ok = execute_plan(plan, image)
                    if not ok:
                        status.set_text("Execution failed.")
                        break

                    # 3. Save edited image for Critic
                    save_image(image, EDITED_PATH)
                    current_path = EDITED_PATH  # next iteration starts from here

                    # 4. Critic
                    status.set_text(f"Iteration {iteration+1} — Verifying...")
                    try:
                        result = call_critic(
                            ORIGINAL_PATH, EDITED_PATH,
                            instruction, plan["verify_questions"]
                        )
                        print(f"[CRITIC] {json.dumps(result, indent=2)}")
                    except Exception as e:
                        status.set_text(f"Critic error: {e}")
                        print(f"[CRITIC ERROR] {e}")
                        break

                    if result["passed"]:
                        status.set_text(
                            f"✅ Done in {iteration+1} iteration(s)!")
                        print("[AGENT] Success!")
                        break
                    else:
                        prev_diagnosis = result["diagnosis"]
                        print(f"[AGENT] Failed: {prev_diagnosis}")
                        if iteration < MAX_ITERATIONS - 1:
                            status.set_text(
                                f"Iteration {iteration+1} failed — replanning...")
                        else:
                            status.set_text(
                                "⚠️ Max iterations reached. Best result shown.")
            else:
                dlg.destroy()

        dialog.connect("response", on_response)
        dialog.show_all()
        Gtk.main()

        return procedure.new_return_values(
            Gimp.PDBStatusType.SUCCESS, GLib.Error()
        )

Gimp.main(AgentEditPlugin.__gtype__, sys.argv)