from pathlib import Path

from pettingzoo.atari import boxing_v2


ROM_ROOT = Path(__file__).resolve().parents[1] / 'atari_roms'


def open_game(rom_root=ROM_ROOT):
    if not (rom_root / 'ROM/boxing/boxing.bin').is_file():
        raise FileNotFoundError(f'Missing Boxing ROM under {rom_root}; run ./install_boxing.sh')
    return boxing_v2.parallel_env(render_mode='rgb_array', auto_rom_install_path=str(rom_root))