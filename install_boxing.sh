#!/usr/bin/env bash
set -euo pipefail

ENV_DIR="env"

ROM_BASE_DIR="$(pwd)/atari_roms"

echo "[1/4] Creating Python virtual environment in ./${ENV_DIR}..."
python3 -m venv "${ENV_DIR}"
source "${ENV_DIR}/bin/activate"

echo "[2/4] Upgrading pip..."
pip install --upgrade pip

echo "[3/4] Installing PettingZoo (Atari), ALE-Py (with bundled ROMs), and Pillow..."
pip install "pettingzoo[atari]" "ale-py>=0.9.0" pillow numpy

echo "[4/4] Linking ALE-Py's bundled Boxing ROM and verifying PettingZoo..."
python3 -c "
import os
import shutil
import ale_py
from pettingzoo.atari import boxing_v2

# Locate boxing.bin bundled inside ale-py
ale_rom = os.path.join(os.path.dirname(ale_py.__file__), 'roms', 'boxing.bin')

# Create the exact folder layout PettingZoo expects: <auto_rom_install_path>/ROM/boxing/boxing.bin
target_dir = os.path.join('${ROM_BASE_DIR}', 'ROM', 'boxing')
os.makedirs(target_dir, exist_ok=True)
shutil.copy2(ale_rom, os.path.join(target_dir, 'boxing.bin'))

# Verify 2-player Boxing environment
env = boxing_v2.parallel_env(render_mode='rgb_array', auto_rom_install_path='${ROM_BASE_DIR}')
obs, infos = env.reset()
print('Success! Agents:', env.agents)
print('Observation shape (H, W, C):', obs['first_0'].shape)
env.close()
"

echo "Done! Activate with: source ${ENV_DIR}/bin/activate"