from pathlib import Path
import pytest
from app.core.ffmpeg import tools
from app.renderer.bg_timeline import ResolvedClip, compose_sequence, sequence_duration


@pytest.mark.parametrize("crossfade", [False, True])
def test_real_composed_sequence_does_not_gain_padding_frames(tmp_path: Path, crossfade: bool):
    clips = []
    for i, color in enumerate(["red", "blue", "green"]):
        source = tmp_path / f"{color}.mp4"
        proc = tools.run(["-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=30:d=1.2", "-c:v", "libx264", "-y", str(source)])
        assert proc.returncode == 0, proc.stderr
        clips.append(ResolvedClip(str(i), str(i), source, "video", 1.2, 0.1, 1.1))
    output = compose_sequence(clips, crossfade, tmp_path / "sequence.mkv", 160, 90, transition_duration=0.2)
    assert abs(tools.probe_duration(output) - sequence_duration(clips, crossfade, 0.2)) <= 1 / 30 + 0.001
