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


def multistep_intermediate_path(step_index):
    """PNG saved after each multi-step op so retries can skip expensive steps."""
    return os.path.join(os.path.dirname(EDITED_PATH), f"multistep_after_{step_index}.png")


def tone_step_only_failed(critic_result, plan):
    """True when only the brightness/contrast question failed in a multi-step plan."""
    answers = critic_result.get("answers", {})
    if not answers:
        return False

    no_questions = [q for q, a in answers.items() if str(a).lower().startswith("n")]
    yes_questions = [q for q, a in answers.items() if str(a).lower().startswith("y")]
    if len(no_questions) != 1 or not yes_questions:
        return False

    q_lower = no_questions[0].lower()
    tone_words = (
        "bright", "brighter", "darker", "dark", "contrast",
        "lighter", "lightness", "exposure",
    )
    if not any(word in q_lower for word in tone_words):
        return False

    steps = plan.get("steps") or []
    return len(steps) >= 2 and steps[-1].get("op") == "brightness_contrast"


def plan_first_step_matches(prev_plan, new_plan):
    """True when step 1 is unchanged so we can reuse its saved intermediate."""
    prev_steps = prev_plan.get("steps") or [prev_plan]
    new_steps = new_plan.get("steps") or [new_plan]
    if len(prev_steps) < 2 or len(new_steps) < 2:
        return False
    return (
        prev_steps[0].get("op") == new_steps[0].get("op")
        and prev_steps[0].get("edit_params") == new_steps[0].get("edit_params")
    )

# ---- HELPERS ------------------------------------------------
def save_image(image, path):
    f = Gio.File.new_for_path(path)
    Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, image, f)


def restore_image_from_path(image, path):
    """Reset the GIMP canvas to match a saved PNG.

    Used before retry iterations so failed attempts do not stack on top
    of each other.
    """
    f = Gio.File.new_for_path(path)
    source = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, f)
    try:
        source_layers = source.get_layers()
        if not source_layers:
            raise RuntimeError(f"No layers in {path}")
        source_layer = source_layers[0]

        for existing in list(image.get_layers()):
            image.remove_layer(existing)

        copy = Gimp.Layer.new_from_drawable(source_layer, image)
        copy.set_name("Background")
        image.insert_layer(copy, None, 0)
        Gimp.displays_flush()
        return True
    finally:
        source.delete()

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

def fill_type(value):
    key = str(value or "background").strip().lower()
    candidates = {
        "background": ("BACKGROUND", "FILL_BACKGROUND", "GIMP_FILL_BACKGROUND"),
        "foreground": ("FOREGROUND", "FILL_FOREGROUND", "GIMP_FILL_FOREGROUND"),
        "white": ("WHITE", "FILL_WHITE", "GIMP_FILL_WHITE"),
        "transparent": ("TRANSPARENT", "FILL_TRANSPARENT", "GIMP_FILL_TRANSPARENT"),
    }
    if not hasattr(Gimp, "FillType"):
        return None
    for name in candidates.get(key, ()):
        if hasattr(Gimp.FillType, name):
            return getattr(Gimp.FillType, name)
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

def apply_brightness_contrast(layer, brightness, contrast):
    """Apply brightness/contrast using the GIMP 3 filter API, with PDB fallback.

    The planner supplies values in [-1.0, 1.0].
    - gimp:brightness-contrast GEGL op expects [-1.0, 1.0] — pass directly.
    - gimp-drawable-brightness-contrast PDB expects [-127, 127] — scale by 127.
    """
    ok = apply_drawable_filter(
        layer,
        "gimp:brightness-contrast",
        "AgentEdit Brightness-Contrast",
        {
            "brightness": brightness,   # already in [-1.0, 1.0]
            "contrast": contrast,
        },
    )
    if ok:
        return True

    # PDB fallback uses the old -127..127 integer scale
    b_pdb = clamp(brightness * 127.0, -127.0, 127.0)
    c_pdb = clamp(contrast * 127.0, -127.0, 127.0)
    return run_pdb_procedure("gimp-drawable-brightness-contrast", {
        "drawable": layer,
        "brightness": b_pdb,
        "contrast": c_pdb,
    })


def apply_blur(layer, radius):
    amount = clamp(float(radius), 0.0, 50.0)
    return apply_drawable_filter(layer, "gegl:gaussian-blur", "AgentEdit Blur", {
        "std-dev-x": amount,
        "std-dev-y": amount,
    })

def selection_bounds(layer):
    try:
        result = layer.mask_bounds()
        if isinstance(result, tuple):
            non_empty = bool(result[0])
            bounds = tuple(result[1:5])
        else:
            non_empty = bool(result)
            bounds = ()
        print(f"[EXECUTOR] selection non_empty={non_empty} bounds={bounds}")
        return non_empty
    except Exception as exc:
        print(f"[EXECUTOR] mask_bounds failed: {exc}")
        return False

def apply_remove_selection(layer, fill):
    if not selection_bounds(layer):
        print("[EXECUTOR] No active selection found. Select the object in GIMP first.")
        return False

    selected_fill = fill_type(fill)
    if selected_fill is None:
        print(f"[EXECUTOR] Unknown fill type: {fill}")
        return False

    try:
        ok = layer.edit_fill(selected_fill)
        if ok:
            print(f"[EXECUTOR] Filled selected region with {fill}")
            return True
    except Exception as exc:
        print(f"[EXECUTOR] layer.edit_fill failed: {exc}")

    return run_pdb_procedure('gimp-drawable-edit-fill', {
        'drawable': layer,
        'fill-type': selected_fill,
    })

REMOVE_OBJECT_SCRIPT = os.path.join(
    os.path.dirname(AGENT_SCRIPT), "remove_object.py"
)
SEGMENT_OBJECT_SCRIPT = os.path.join(
    os.path.dirname(AGENT_SCRIPT), "segment_object.py"
)
RECOLOR_SCRIPT = os.path.join(
    os.path.dirname(AGENT_SCRIPT), "recolor.py"
)
DETECT_OBJECT_SCRIPT = os.path.join(
    os.path.dirname(AGENT_SCRIPT), "detect_object.py"
)


def load_gpt_result_into_image(image, result_path, layer_name):
    f = Gio.File.new_for_path(result_path)
    result_image = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, f)

    result_layers = result_image.get_layers()
    if not result_layers:
        result_image.delete()
        raise RuntimeError("Loaded result image has no layers")

    replace_image_content(image, result_layers[0], layer_name)
    result_image.delete()


def run_gpt_subprocess(script_path, args, timeout=360):
    if not os.path.exists(script_path):
        print(f"[EXECUTOR] Script not found: {script_path}")
        return None

    print(f"[EXECUTOR] Calling {os.path.basename(script_path)}...")
    result = subprocess.run(args, capture_output=True, text=True, env=os.environ.copy(), timeout=timeout)

    stderr = result.stderr.strip()
    if stderr:
        label = os.path.basename(script_path).replace(".py", "").upper()
        print(f"[{label} stderr]: {stderr}")

    if result.returncode != 0 or not result.stdout.strip():
        stdout = result.stdout.strip()
        try:
            err = json.loads(stdout)
            print(f"[EXECUTOR] GPT script failed: {err.get('error', stdout)}")
        except Exception:
            print(f"[EXECUTOR] GPT script exited with code {result.returncode}")
        return None

    result_path = result.stdout.strip()
    if not os.path.exists(result_path):
        print(f"[EXECUTOR] Result file not found: {result_path}")
        return None

    return result_path

def _make_gegl_color(r, g, b):
    """Create a Gegl.Color from 0-255 RGB values (GIMP 3 color API)."""
    from gi.repository import Gegl
    color = Gegl.Color.new("white")
    color.set_rgba(r / 255.0, g / 255.0, b / 255.0, 1.0)
    return color


def _sample_color_at(layer, x, y):
    """Return (r, g, b) 0-255 by reading one pixel via GIMP PDB.

    In GIMP 3, gimp-drawable-get-pixel returns a Gimp.Color object.
    """
    pdb = Gimp.get_pdb()
    proc = pdb.lookup_procedure("gimp-drawable-get-pixel")
    if not proc:
        return None
    cfg = proc.create_config()
    cfg.set_property("drawable", layer)
    cfg.set_property("x-coord", x)
    cfg.set_property("y-coord", y)
    result = proc.run(cfg)
    # Index 1 is the color value; in GIMP 3 this is a Gimp.Color / Gegl.Color
    color_val = result.index(1)
    try:
        rgba = color_val.get_rgba()          # (r, g, b, a) as 0-1 floats
        return (int(rgba[0] * 255), int(rgba[1] * 255), int(rgba[2] * 255))
    except Exception:
        pass
    try:
        rgb = color_val.get_rgb()
        return (int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255))
    except Exception:
        pass
    return None


def gimp_fill_from_edges(image, layer, polygon_coords, sample_margin=14):
    """Fill the active selection with the median color sampled just outside it.

    Uses GIMP's own pixel API — no PIL needed.
    Works well for uniform backgrounds (floors, walls, tables).
    """
    img_w = image.get_width()
    img_h = image.get_height()

    xs = polygon_coords[0::2]
    ys = polygon_coords[1::2]
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)

    r_vals, g_vals, b_vals = [], [], []
    for j in range(0, len(polygon_coords), 2):
        px, py = polygon_coords[j], polygon_coords[j + 1]
        dx, dy = px - cx, py - cy
        dist = (dx * dx + dy * dy) ** 0.5 or 1.0
        sx = max(0, min(img_w - 1, int(px + dx / dist * sample_margin)))
        sy = max(0, min(img_h - 1, int(py + dy / dist * sample_margin)))
        try:
            rgb = _sample_color_at(layer, sx, sy)
            if rgb:
                r_vals.append(rgb[0])
                g_vals.append(rgb[1])
                b_vals.append(rgb[2])
        except Exception as exc:
            print(f"[EXECUTOR] sample ({sx},{sy}) failed: {exc}")

    if r_vals:
        r = int(sum(r_vals) / len(r_vals))
        g = int(sum(g_vals) / len(g_vals))
        b = int(sum(b_vals) / len(b_vals))
    else:
        r, g, b = 220, 215, 205  # neutral warm grey fallback

    print(f"[EXECUTOR] Edge-sampled fill color: RGB({r},{g},{b})")

    try:
        bg = _make_gegl_color(r, g, b)
        Gimp.context_set_background(bg)
    except Exception as exc:
        print(f"[EXECUTOR] set_background failed: {exc}")

    run_pdb_procedure("gimp-drawable-edit-fill", {
        "drawable": layer,
        "fill-type": fill_type("background"),
    })


def gimp_inpaint_regions(image, layer, detections):
    """Free-select the detected object polygon, then fill with edge-sampled color.

    1. _apply_polygon_selection — lasso using GPT-4o's 20-32 pt silhouette polygon
                                  (falls back to bbox rect if the polygon API fails)
    2. _fill_from_bbox_edges    — sample pixels just outside each detection's bbox,
                                  average them, and fill the selection with that color
    Clears the selection when done.
    """
    ok = _apply_polygon_selection(image, detections, feather=4.0)
    if not ok:
        print("[EXECUTOR] Could not establish selection — aborting inpaint")
        return False

    print("[EXECUTOR] Filling selection with edge-sampled background color")
    _fill_from_bbox_edges(image, layer, detections)

    try:
        Gimp.selection_none(image)
    except Exception:
        run_pdb_procedure("gimp-selection-none", {"image": image})

    Gimp.displays_flush()
    return True


def _run_sam_segmentation(image_path, detection, output_mask_path):
    """Feed detection data to SAM 2 on Replicate; return mask PNG path.

    Uses a bbox prompt when Grounding DINO provided one (more accurate),
    otherwise falls back to a center-point prompt (GPT-4o fallback path).

    Returns the saved mask path on success, or None if SAM is unavailable /
    the Replicate token is missing (falls back to polygon/center-rect selection).
    """
    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token or token == "your-replicate-token-here":
        print("[EXECUTOR] No REPLICATE_API_TOKEN — skipping SAM segmentation")
        return None

    center = detection.get("center", [])
    bbox = detection.get("bbox", [])

    if not center or len(center) < 2:
        print("[EXECUTOR] Detection has no center point — skipping SAM")
        return None

    cx, cy = int(center[0]), int(center[1])
    # Always pass center point; also pass bbox if available (used for tiebreaking)
    args = [
        PYTHON, SEGMENT_OBJECT_SCRIPT,
        image_path, output_mask_path,
        str(cx), str(cy),
    ]
    if bbox and len(bbox) >= 4:
        args += [str(int(bbox[0])), str(int(bbox[1])), str(int(bbox[2])), str(int(bbox[3]))]
        print(f"[EXECUTOR] Running SAM 2 auto+pick: center ({cx},{cy}) bbox ({bbox[0]},{bbox[1]})→({bbox[2]},{bbox[3]})...")
    else:
        print(f"[EXECUTOR] Running SAM 2 auto+pick: center ({cx},{cy})...")
    result = subprocess.run(
        args, capture_output=True, text=True,
        env=os.environ.copy(), timeout=120,
    )
    stderr = result.stderr.strip()
    if stderr:
        print(f"[SAM stderr]: {stderr}")

    stdout = result.stdout.strip()
    if result.returncode != 0 or not stdout:
        print(f"[EXECUTOR] SAM segmentation failed (exit={result.returncode}, stdout={stdout!r})")
        return None

    # SAM prints {"error": "..."} to stdout on failure
    if stdout.startswith("{"):
        print(f"[EXECUTOR] SAM returned error JSON: {stdout}")
        return None

    if not os.path.exists(stdout):
        print(f"[EXECUTOR] SAM mask not found at: {stdout}")
        return None

    return stdout


def mask_png_to_selection(image, mask_path, feather=2.0):
    """Convert a binary mask PNG to an active GIMP selection (marching ants).

    The mask must be the same size as the image (white = selected area).
    Strategy:
      1. Load the mask PNG as a temporary GIMP image and flatten it.
      2. Scale to match the target image if needed.
      3. Insert the mask as a temporary layer on top of the target image.
      4. Use by-color-select to select the white (object) pixels on that layer.
      5. Remove the temporary layer — selection stays active.
      6. Feather the selection edge.
    This avoids the channel/clipboard API which behaves inconsistently in GIMP 3.
    Returns True on success.
    """
    from gi.repository import Gegl

    f = Gio.File.new_for_path(mask_path)
    mask_img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, f)

    try:
        mask_img.flatten()
        mask_layer = mask_img.get_layers()[0]

        # Scale to match target image if SAM returned a different size
        img_w, img_h = image.get_width(), image.get_height()
        if mask_layer.get_width() != img_w or mask_layer.get_height() != img_h:
            mask_img.scale(img_w, img_h)
            mask_img.flatten()
            mask_layer = mask_img.get_layers()[0]

        # Insert mask as a temporary layer in the target image
        # GIMP 3: class method on Gimp.Layer, not module-level Gimp.layer_new_from_drawable
        temp_layer = Gimp.Layer.new_from_drawable(mask_layer, image)
        temp_layer.set_name("__SAM_MASK_TEMP__")
        image.insert_layer(temp_layer, None, -1)

        # Select white pixels (the object) on the temp layer
        white = Gegl.Color.new("white")
        selected = False
        try:
            image.select_color(Gimp.ChannelOps.REPLACE, temp_layer, white)
            selected = True
        except Exception as exc1:
            print(f"[EXECUTOR] image.select_color failed ({exc1}), trying PDB")
            try:
                run_pdb_procedure("gimp-by-color-select", {
                    "drawable": temp_layer,
                    "color": white,
                    "threshold": 50,
                    "operation": Gimp.ChannelOps.REPLACE,
                    "antialias": True,
                    "feather": False,
                    "feather-radius": 0.0,
                    "sample-merged": False,
                })
                selected = True
            except Exception as exc2:
                print(f"[EXECUTOR] gimp-by-color-select also failed: {exc2}")

        # Always remove the temp layer (selection persists after layer removal)
        image.remove_layer(temp_layer)

        if not selected:
            return False

        # Optional feather for a smooth edge
        if feather > 0:
            try:
                Gimp.selection_feather(image, feather)
            except Exception:
                try:
                    run_pdb_procedure("gimp-selection-feather", {
                        "image": image, "radius": feather
                    })
                except Exception:
                    pass

        print("[EXECUTOR] SAM mask converted to GIMP selection")
        return True

    except Exception as exc:
        print(f"[EXECUTOR] mask_png_to_selection failed: {exc}")
        return False
    finally:
        mask_img.delete()


def _detect_objects(image, target):
    """Run detect_object.py and return a list of {center, bbox} dicts, or None."""
    src_path = os.path.join(os.path.dirname(EDITED_PATH), "detect_input.png")
    save_image(image, src_path)

    detect_result = subprocess.run(
        [PYTHON, DETECT_OBJECT_SCRIPT, src_path, target],
        capture_output=True, text=True,
        env=os.environ.copy(), timeout=60,
    )
    stderr = detect_result.stderr.strip()
    if stderr:
        print(f"[DETECT stderr]: {stderr}")

    stdout = detect_result.stdout.strip()

    # Always try to parse JSON — error messages arrive even on non-zero exit
    if stdout:
        try:
            detections = json.loads(stdout)
            if isinstance(detections, dict) and "error" in detections:
                print(f"[EXECUTOR] Detection error: {detections['error']}")
                return None
        except Exception:
            print(f"[EXECUTOR] Detection returned invalid JSON: {stdout}")
            return None
    else:
        print(f"[EXECUTOR] Detection script produced no output (exit {detect_result.returncode})")
        return None

    if not detections:
        print(f"[EXECUTOR] Detector could not find '{target}' in the image")
        return None

    return detections


def _select_polygon_or_bbox(image, det, op):
    """Apply a single detection as a free-select polygon, falling back to a center rect.

    Tries approaches in order:
      1. image.select_polygon (GIMP 3 GI)  — lasso using all polygon points (legacy)
      2. PDB gimp-image-select-polygon      — same via PDB (legacy)
      3. gimp-image-select-rectangle        — bounding box if present
      4. Small rectangle around center point — last-resort fallback
    """
    pts = det.get("points", [])
    bbox = det.get("bbox", [])
    center = det.get("center", [])
    img_w = image.get_width()
    img_h = image.get_height()

    # Attempt 1 & 2: polygon free-select (requires ≥ 3 points = 6 numbers)
    if len(pts) >= 6:
        coords = [float(v) for v in pts]
        n_pts = len(coords) // 2
        print(f"[EXECUTOR]   free-select polygon ({n_pts} pts)")

        try:
            image.select_polygon(op, coords)
            return True
        except Exception as exc:
            print(f"[EXECUTOR]   image.select_polygon failed: {exc}")

        try:
            pdb = Gimp.get_pdb()
            proc = pdb.lookup_procedure("gimp-image-select-polygon")
            if proc:
                cfg = proc.create_config()
                cfg.set_property("image", image)
                cfg.set_property("operation", op)
                cfg.set_property("segs", coords)
                proc.run(cfg)
                return True
        except Exception as exc:
            print(f"[EXECUTOR]   PDB gimp-image-select-polygon failed: {exc}")

    # Attempt 3: bounding-box rectangle (if bbox was provided)
    if bbox and len(bbox) >= 4:
        x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
        x1 = max(0, x1); y1 = max(0, y1)
        x2 = min(img_w, x2); y2 = min(img_h, y2)
        print(f"[EXECUTOR]   fallback bbox rect ({x1},{y1})→({x2},{y2})")
        run_pdb_procedure("gimp-image-select-rectangle", {
            "image": image, "operation": op,
            "x": x1, "y": y1,
            "width": max(1, x2 - x1), "height": max(1, y2 - y1),
        })
        return True

    # Attempt 4: 100x100 rect around center point (SAM failed and no other coords)
    if center and len(center) >= 2:
        cx, cy = int(center[0]), int(center[1])
        half = 50
        x1 = max(0, cx - half); y1 = max(0, cy - half)
        x2 = min(img_w, cx + half); y2 = min(img_h, cy + half)
        print(f"[EXECUTOR]   fallback center rect ({x1},{y1})→({x2},{y2})")
        run_pdb_procedure("gimp-image-select-rectangle", {
            "image": image, "operation": op,
            "x": x1, "y": y1,
            "width": max(1, x2 - x1), "height": max(1, y2 - y1),
        })
        return True

    return False


def _apply_polygon_selection(image, detections, feather=4.0):
    """Build a GIMP free-select (lasso) from GPT-4o polygon boundaries.

    Each detection's polygon is applied with the free-select tool so the
    selection follows the object's actual silhouette, not a bounding box.
    Multiple detections are unioned (ADD).
    """
    any_selected = False
    for i, det in enumerate(detections):
        op = Gimp.ChannelOps.REPLACE if i == 0 else Gimp.ChannelOps.ADD
        print(f"[EXECUTOR] Object {i+1}:")
        if _select_polygon_or_bbox(image, det, op):
            any_selected = True

    if not any_selected:
        return False

    if feather > 0:
        try:
            Gimp.selection_feather(image, feather)
        except Exception:
            try:
                run_pdb_procedure("gimp-selection-feather", {"image": image, "radius": feather})
            except Exception:
                pass

    return True


def _fill_from_bbox_edges(image, layer, detections, sample_margin=10):
    """Sample pixels just outside each detection's bbox, average them, and fill.

    Samples a ring of points around the outside edge of each bounding box,
    averages their colors, then sets that as the background and fills the
    current selection. Works well for objects against a uniform background.
    """
    img_w = image.get_width()
    img_h = image.get_height()
    r_vals, g_vals, b_vals = [], [], []

    for det in detections:
        bbox = det.get("bbox", [])
        if bbox and len(bbox) >= 4:
            x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
        elif det.get("center") and len(det["center"]) >= 2:
            # No bbox: use a 100x100 region around the center point as the sampling area.
            cx, cy = int(det["center"][0]), int(det["center"][1])
            half = 50
            x1 = max(0, cx - half); y1 = max(0, cy - half)
            x2 = min(img_w, cx + half); y2 = min(img_h, cy + half)
        else:
            continue
        step = max(1, (x2 - x1) // 8)

        sample_pts = []
        # Top and bottom strips
        for x in range(x1, x2, step):
            sample_pts.append((x, max(0, y1 - sample_margin)))
            sample_pts.append((x, min(img_h - 1, y2 + sample_margin)))
        # Left and right strips
        step_v = max(1, (y2 - y1) // 8)
        for y in range(y1, y2, step_v):
            sample_pts.append((max(0, x1 - sample_margin), y))
            sample_pts.append((min(img_w - 1, x2 + sample_margin), y))

        for sx, sy in sample_pts:
            rgb = _sample_color_at(layer, sx, sy)
            if rgb:
                r_vals.append(rgb[0])
                g_vals.append(rgb[1])
                b_vals.append(rgb[2])

    if r_vals:
        r = int(sum(r_vals) / len(r_vals))
        g = int(sum(g_vals) / len(g_vals))
        b = int(sum(b_vals) / len(b_vals))
    else:
        r, g, b = 220, 215, 205  # neutral warm grey fallback

    print(f"[EXECUTOR] Edge-sampled fill color: RGB({r},{g},{b})")
    try:
        Gimp.context_set_background(_make_gegl_color(r, g, b))
    except Exception as exc:
        print(f"[EXECUTOR] set_background failed: {exc}")

    run_pdb_procedure("gimp-drawable-edit-fill", {
        "drawable": layer,
        "fill-type": fill_type("background"),
    })


def apply_select_object(image, layer, target):
    """Select an object using SAM 2 pixel-precise segmentation (with polygon fallback).

    Pipeline:
      1. GPT-4o locates the object and returns a bounding box.
      2. SAM 2 (Replicate) segments the exact pixels inside that box → mask PNG.
      3. GIMP converts the mask to a marching-ants selection.
    Falls back to GPT-4o polygon lasso if SAM is unavailable.
    The selection is left active for the user.
    Returns True on success.
    """
    print(f"[EXECUTOR] GPT-4o locating '{target}'…")
    detections = _detect_objects(image, target)
    if not detections:
        return False

    # Try SAM 2 for the first (most prominent) detection
    src_path = os.path.join(os.path.dirname(EDITED_PATH), "detect_input.png")
    mask_path = os.path.join(os.path.dirname(EDITED_PATH), "sam_mask.png")

    sam_ok = False
    if detections:
        mask_result = _run_sam_segmentation(src_path, detections[0], mask_path)
        if mask_result:
            sam_ok = mask_png_to_selection(image, mask_result, feather=2.0)
            if sam_ok and len(detections) > 1:
                # Union additional detections with polygon fallback
                _apply_polygon_selection(image, detections[1:], feather=2.0)

    if not sam_ok:
        print(f"[EXECUTOR] SAM unavailable — using polygon lasso for '{target}'")
        sam_ok = _apply_polygon_selection(image, detections, feather=2.0)

    if sam_ok:
        Gimp.displays_flush()
        method = "SAM 2 pixel mask" if mask_result else "polygon lasso"
        print(f"[EXECUTOR] Selection active — '{target}' outlined via {method}")

    return sam_ok


def apply_remove_object(image, layer, target, fill_prompt, removal_type="object"):
    """Detect object with GPT-4o, then remove it using GIMP's inpainting.

    For color-based removal, delegates to the remove_object.py color path.
    For object removal: GPT-4o gives bbox → GIMP selects it → smart fill.
    """
    src_path = os.path.join(os.path.dirname(EDITED_PATH), "remove_input.png")
    save_image(image, src_path)

    if removal_type == "color":
        out_path = os.path.join(os.path.dirname(EDITED_PATH), "remove_object_result.png")
        args = [PYTHON, REMOVE_OBJECT_SCRIPT, src_path, target, fill_prompt, out_path, "color"]
        result_path = run_gpt_subprocess(REMOVE_OBJECT_SCRIPT, args)
        if not result_path:
            return False
        print(f"[EXECUTOR] Loading color-removal result from {result_path}")
        try:
            load_gpt_result_into_image(image, result_path, "Color Removal Result")
            print("[EXECUTOR] Loaded color removal result into GIMP")
            return True
        except Exception as exc:
            print(f"[EXECUTOR] Failed to load color removal result: {exc}")
            return False

    # Object removal: GPT-4o locates → SAM segments → select → smart fill
    print(f"[EXECUTOR] Step 1: GPT-4o locating '{target}'...")
    detections = _detect_objects(image, target)
    if not detections:
        return False

    print(f"[EXECUTOR] Detected {len(detections)} object(s)")

    # Try SAM 2 for a pixel-precise selection before filling
    mask_path = os.path.join(os.path.dirname(EDITED_PATH), "sam_mask_remove.png")
    sam_ok = False
    mask_result = _run_sam_segmentation(src_path, detections[0], mask_path)
    if mask_result:
        sam_ok = mask_png_to_selection(image, mask_result, feather=4.0)
        if sam_ok and len(detections) > 1:
            _apply_polygon_selection(image, detections[1:], feather=4.0)

    if not sam_ok:
        print(f"[EXECUTOR] SAM unavailable — using polygon selection for removal")
        _apply_polygon_selection(image, detections, feather=4.0)

    # Fill the active selection with edge-sampled background color
    print(f"[EXECUTOR] Step 2: Filling {len(detections)} region(s)...")
    _fill_from_bbox_edges(image, layer, detections)
    try:
        Gimp.selection_none(image)
    except Exception:
        run_pdb_procedure("gimp-selection-none", {"image": image})
    Gimp.displays_flush()
    return True


def apply_gpt_recolor(image, layer, params, referent=""):
    """Export the current canvas and run gpt-image recolor."""
    src_path = os.path.join(os.path.dirname(EDITED_PATH), "recolor_input.png")
    out_path = os.path.join(os.path.dirname(EDITED_PATH), "recolor_result.png")
    save_image(image, src_path)

    args = [PYTHON, RECOLOR_SCRIPT, src_path, out_path, json.dumps(params)]
    args.append(referent if referent else "")

    # If target is "selected object", pass the SAM mask so GPT edits only that region
    target = str(params.get("target", "")).strip().lower()
    if target == "selected object":
        mask_path = os.path.join(os.path.dirname(EDITED_PATH), "sam_mask.png")
        if os.path.exists(mask_path):
            args.append(mask_path)
            print(f"[EXECUTOR] Passing SAM mask to recolor: {mask_path}")
        else:
            print("[EXECUTOR] No SAM mask found for 'selected object' recolor — proceeding without mask")

    result_path = run_gpt_subprocess(RECOLOR_SCRIPT, args)
    if not result_path:
        return False

    print(f"[EXECUTOR] Loading recolor result from {result_path}")
    try:
        load_gpt_result_into_image(image, result_path, "AI Recolor Result")
        print("[EXECUTOR] Loaded AI recolor result into GIMP")
        return True
    except Exception as exc:
        print(f"[EXECUTOR] Failed to load recolor result: {exc}")
        return False


def replace_image_content(image, source_layer, layer_name="Background"):
    for existing in list(image.get_layers()):
        image.remove_layer(existing)

    copy = Gimp.Layer.new_from_drawable(source_layer, image)
    copy.set_name(layer_name)
    image.insert_layer(copy, None, 0)
    Gimp.displays_flush()
    return copy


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

def get_working_layer(image):
    """Return the drawable edits should target after prior steps."""
    layers = image.get_layers()
    if not layers:
        return None
    return layers[0]


def clear_selection(image):
    """Clear the active selection so the next step affects the whole image."""
    try:
        Gimp.selection_none(image)
    except Exception:
        run_pdb_procedure("gimp-selection-none", {"image": image})


def _should_keep_selection_after_step(step, step_index, total_steps):
    """Keep marching ants when select_object is final, or before remove_selection."""
    if step.get("op") != "select_object":
        return False
    if step_index == total_steps:
        return True
    return step.get("_next_op") == "remove_selection"


def execute_plan(plan, image, start_step=0):
    layer = get_working_layer(image)
    if not layer:
        print("[EXECUTOR] No layers found")
        return False

    steps = plan.get("steps")
    if not steps:
        if start_step > 0:
            return True
        return execute_step(plan, image, layer)

    if not isinstance(steps, list):
        print("[EXECUTOR] Invalid steps: expected list")
        return False

    total = len(steps)
    if start_step >= total:
        return True

    if start_step > 0:
        print(f"[EXECUTOR] Resuming multi-step plan from step {start_step + 1}/{total}")

    print(f"[EXECUTOR] Multi-step plan: {total} step(s)")

    for index, step in enumerate(steps[start_step:], start=start_step + 1):
        op = str(step.get("op", "")).strip()
        next_op = str(steps[index].get("op", "")).strip() if index < total else ""
        step = dict(step)
        step["_next_op"] = next_op

        if op != "remove_selection":
            clear_selection(image)

        print(f"[EXECUTOR] ---- Step {index}/{total} ({op}) ----")
        if not execute_step(step, image, layer):
            return False

        layer = get_working_layer(image)
        if not layer:
            print("[EXECUTOR] No layers found after step")
            return False

        if not _should_keep_selection_after_step(step, index, total):
            if op != "remove_selection":
                clear_selection(image)

        save_image(image, multistep_intermediate_path(index))
        Gimp.displays_flush()

    return True

def execute_step(plan, image, layer):
    op = plan.get("op", "recolor")
    params = plan.get("edit_params", {})

    if op == "recolor":
        hue_shift    = float(params.get("hue_shift", 0.0))
        saturation   = float(params.get("saturation_change", 0.0))
        lightness    = float(params.get("lightness_change", 0.0))
        red_adj      = float(params.get("red_adjustment", 0.0))
        yellow_adj   = float(params.get("yellow_adjustment", 0.0))
        referent     = str(plan.get("referent", "the image")).strip()

        print(f"[EXECUTOR] recolor hue={hue_shift} sat={saturation} "
              f"light={lightness} red={red_adj} yellow={yellow_adj}")
        ok = apply_gpt_recolor(image, layer, params, referent)
        if not ok:
            print("[EXECUTOR] Recolor operation failed")
            return False

        return True

    elif op == "remove":
        print("[EXECUTOR] Unsupported op: remove. Current plugin supports recolor and brightness_contrast.")
        return False

    elif op == "brightness_contrast":
        brightness = normalize_unit_interval(params.get("brightness", 0.0))
        contrast = normalize_unit_interval(params.get("contrast", 0.0))
        print(f"[EXECUTOR] brightness={brightness} contrast={contrast}")
        ok = apply_brightness_contrast(layer, brightness, contrast)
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

    elif op == "remove_selection":
        fill = str(params.get("fill", "background")).strip().lower()
        print(f"[EXECUTOR] remove_selection fill={fill}")
        ok = apply_remove_selection(layer, fill)
        if not ok:
            print("[EXECUTOR] Remove selection operation failed")
            return False

        return True

    elif op == "remove_object":
        target = str(params.get("target", "")).strip()
        fill_prompt = str(params.get("fill_prompt", "clean background")).strip()
        removal_type = str(params.get("removal_type", "object")).strip()
        print(f"[EXECUTOR] remove_object target='{target}' fill='{fill_prompt}' type={removal_type}")
        ok = apply_remove_object(image, layer, target, fill_prompt, removal_type)
        if not ok:
            print("[EXECUTOR] Remove object operation failed")
            return False

        return True

    elif op == "select_object":
        target = str(params.get("target", "")).strip()
        print(f"[EXECUTOR] select_object target='{target}'")
        ok = apply_select_object(image, layer, target)
        if not ok:
            print("[EXECUTOR] Select object operation failed")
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
                prev_plan = None
                prev_critic_result = None
                best_edited_path = None
                MAX_ITERATIONS = 3

                current_path = ORIGINAL_PATH

                for iteration in range(MAX_ITERATIONS):
                    print(f"\n[AGENT] ---- Iteration {iteration+1} ----")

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

                    # Retry only the tone step when step 1 already succeeded.
                    start_step = 0
                    restore_path = ORIGINAL_PATH
                    intermediate = multistep_intermediate_path(1)
                    if (
                        iteration > 0
                        and prev_critic_result
                        and prev_plan
                        and tone_step_only_failed(prev_critic_result, prev_plan)
                        and plan_first_step_matches(prev_plan, plan)
                        and os.path.exists(intermediate)
                    ):
                        restore_path = intermediate
                        start_step = 1
                        print("[AGENT] Retrying tone step only — reusing step 1 result")

                    status.set_text(f"Iteration {iteration+1} — Executing...")
                    try:
                        restore_image_from_path(image, restore_path)
                    except Exception as e:
                        status.set_text(f"Restore error: {e}")
                        print(f"[EXECUTOR] Failed to restore canvas: {e}")
                        break

                    ok = execute_plan(plan, image, start_step=start_step)
                    if not ok:
                        status.set_text("Execution failed.")
                        break

                    save_image(image, EDITED_PATH)
                    best_edited_path = EDITED_PATH
                    current_path = EDITED_PATH

                    status.set_text(f"Iteration {iteration+1} — Verifying...")
                    try:
                        steps_note = ""
                        if plan.get("steps"):
                            steps_note = (
                                "\n\nSteps applied:\n"
                                + json.dumps(plan["steps"], indent=2)
                            )

                        # select_object doesn't change pixels — marching ants are
                        # animated in GIMP and never appear in a saved PNG screenshot.
                        # Auto-pass if all steps are select_object.
                        all_ops = [s.get("op", "") for s in (plan.get("steps") or [plan])]
                        if all(op == "select_object" for op in all_ops):
                            result = {
                                "passed": True,
                                "answers": {"Selection applied": "yes"},
                                "diagnosis": "",
                            }
                            print("[CRITIC] select_object — auto-pass (selection is in GIMP, not visible in PNG)")
                        else:
                            result = call_critic(
                                ORIGINAL_PATH, EDITED_PATH,
                                instruction + steps_note, plan["verify_questions"]
                            )
                        print(f"[CRITIC] {json.dumps(result, indent=2)}")
                    except Exception as e:
                        status.set_text(f"Critic error: {e}")
                        print(f"[CRITIC ERROR] {e}")
                        break

                    if result["passed"]:
                        status.set_text(
                            f"Done in {iteration+1} iteration(s)!")
                        print("[AGENT] Success!")
                        break

                    prev_diagnosis = result["diagnosis"]
                    prev_plan = plan
                    prev_critic_result = result
                    print(f"[AGENT] Failed: {prev_diagnosis}")

                    # Keep the last edit on canvas while replanning — do not revert.
                    if iteration < MAX_ITERATIONS - 1:
                        status.set_text(
                            f"Iteration {iteration+1} failed — retrying tone adjustment...")
                    else:
                        if best_edited_path:
                            try:
                                restore_image_from_path(image, best_edited_path)
                            except Exception as e:
                                print(f"[AGENT] Failed to restore best result: {e}")
                        status.set_text(
                            "Max iterations — showing best result.")
            else:
                dlg.destroy()

        dialog.connect("response", on_response)
        dialog.show_all()
        Gtk.main()

        return procedure.new_return_values(
            Gimp.PDBStatusType.SUCCESS, GLib.Error()
        )

Gimp.main(AgentEditPlugin.__gtype__, sys.argv)