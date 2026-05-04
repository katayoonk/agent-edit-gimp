#!/bin/bash
echo "====================================="
echo " AgentEdit Setup Script (macOS/Linux)"
echo "====================================="
echo ""

# Get project directory (where this script lives)
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Project directory: $PROJECT_DIR"

# ---- Detect OS ----
if [[ "$OSTYPE" == "darwin"* ]]; then
    GIMP_PLUGIN_DIR="$HOME/Library/Application Support/GIMP/3.2/plug-ins"
    echo "Detected: macOS"
else
    GIMP_PLUGIN_DIR="$HOME/.config/GIMP/3.2/plug-ins"
    echo "Detected: Linux"
fi

# ---- Create .env from .env.example if missing ----
if [ ! -f "$PROJECT_DIR/.env" ]; then
    if [ -f "$PROJECT_DIR/.env.example" ]; then
        cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
        echo "Created .env from .env.example"
    else
        echo "OPENAI_API_KEY=your-key-here" > "$PROJECT_DIR/.env"
        echo "PYTHON_PATH=$(which python3)" >> "$PROJECT_DIR/.env"
        echo "Created blank .env"
    fi
else
    echo ".env already exists - skipping"
fi

# ---- Remove PROJECT_DIR from .env (marker file handles it) ----
sed -i.bak '/^PROJECT_DIR=/d' "$PROJECT_DIR/.env" 2>/dev/null
rm -f "$PROJECT_DIR/.env.bak"

# ---- Auto-detect Python ----
PYTHON_PATH=$(which python3.11 2>/dev/null || which python3 2>/dev/null || which python 2>/dev/null)
if [ -n "$PYTHON_PATH" ]; then
    echo "Detected Python at: $PYTHON_PATH"
    # Update or add PYTHON_PATH in .env
    if grep -q "^PYTHON_PATH=" "$PROJECT_DIR/.env"; then
        sed -i.bak "s|^PYTHON_PATH=.*|PYTHON_PATH=$PYTHON_PATH|" "$PROJECT_DIR/.env"
        rm -f "$PROJECT_DIR/.env.bak"
    else
        echo "PYTHON_PATH=$PYTHON_PATH" >> "$PROJECT_DIR/.env"
    fi
    echo "Updated PYTHON_PATH in .env"
else
    echo "WARNING: Python not found. Set PYTHON_PATH manually in .env"
fi

# ---- Create required directories ----
mkdir -p "$PROJECT_DIR/results/outputs"
mkdir -p "$PROJECT_DIR/benchmark/images"
echo "Created results/outputs and benchmark/images directories"

# ---- Create marker file ----
touch "$PROJECT_DIR/.agentdit_root"
echo "Created .agentdit_root marker file"

# ---- Make plugin executable ----
chmod +x "$PROJECT_DIR/gimp-plugin/agent_edit/agent_edit.py"
echo "Made plugin executable"

# ---- Set up GIMP plugin symlink ----
LINK_TARGET="$PROJECT_DIR/gimp-plugin/agent_edit"
LINK_NAME="$GIMP_PLUGIN_DIR/agent_edit"

echo ""
echo "Setting up GIMP plugin symlink..."
mkdir -p "$GIMP_PLUGIN_DIR"

# Remove existing link or folder
if [ -L "$LINK_NAME" ] || [ -d "$LINK_NAME" ]; then
    echo "Removing existing plugin folder/link..."
    rm -rf "$LINK_NAME"
fi

# Create symlink
ln -s "$LINK_TARGET" "$LINK_NAME"
if [ $? -eq 0 ]; then
    echo "GIMP plugin symlink created successfully!"
else
    echo "WARNING: Symlink creation failed."
    echo "Remove any existing plugin folder/link, then manually run:"
    echo "ln -s \"$LINK_TARGET\" \"$LINK_NAME\""
fi

# ---- Install Python dependencies ----
echo ""
if [ -n "$PYTHON_PATH" ]; then
    echo "Installing Python dependencies..."
    "$PYTHON_PATH" -m pip install -r "$PROJECT_DIR/requirements.txt"
else
    echo "Skipping dependency install because Python was not detected."
    echo "After setting PYTHON_PATH in .env, run:"
    echo "  python3 -m pip install -r \"$PROJECT_DIR/requirements.txt\""
fi

echo ""
echo "====================================="
echo " Setup complete!"
echo "====================================="
echo ""
echo "Next steps:"
echo "1. Edit .env and set your OPENAI_API_KEY"
echo "2. Verify PYTHON_PATH in .env if Python was not detected"
echo "3. Launch GIMP"
echo "4. Open any image in GIMP"
echo "5. Go to Filters -> Agent -> Agent Edit"
echo ""
