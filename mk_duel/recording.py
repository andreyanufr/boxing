import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont


@contextmanager
def recording(output, fps, models):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.with_suffix('.jsonl').open('x') as events, TemporaryDirectory(dir=output.parent) as staging:
        pending = Path(staging) / 'frame.tmp'
        snapshot = output.with_name('last.png')
        encoder = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-nostdin', '-n', '-f', 'rawvideo',
                                    '-pix_fmt', 'rgb24', '-s', '480x710', '-r', str(fps), '-i', 'pipe:0',
                                    '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(output)],
                                   stdin=subprocess.PIPE)
        def render_frame(frame, event):
            canvas = Image.new('RGB', (480, 710))
            canvas.paste(Image.fromarray(frame).resize((480, 630), Image.Resampling.NEAREST), (0, 80))
            draw = ImageDraw.Draw(canvas)
            for index, (slot, name) in enumerate(models.items()):
                label = f'P{index+1} {slot}: {name} [{event["decisions"][slot]["status"]}]'
                font = ImageFont.load_default(size=15)
                while draw.textlength(label, font=font) > 470 and font.size > 7:
                    font = ImageFont.load_default(size=font.size-1)
                draw.text((4, 4 + 25*index), label, fill=('white', 'skyblue')[index], font=font)
            draw.text((4, 55), f'Step {event["step"]}', fill='white')
            return canvas

        def append(frames, event):
            batch = list(frames) if isinstance(frames, (list, tuple)) else [frames]
            canvas = None
            for frame in batch:
                canvas = render_frame(frame, event)
                encoder.stdin.write(canvas.tobytes())
            if canvas is not None:
                canvas.save(pending, format='PNG')
                pending.replace(snapshot)
            events.write(json.dumps(event) + '\n')
            events.flush()
        try:
            yield append
        finally:
            try:
                encoder.stdin.close()
            finally:
                if encoder.wait() != 0:
                    raise RuntimeError(f'FFmpeg could not encode {output}')