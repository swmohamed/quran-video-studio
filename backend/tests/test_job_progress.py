from app.models.schemas import RenderRequest
from app.renderer.jobs import Job, JobError, _update
import pytest


def test_optional_outputs_share_progress_budget():
    job = Job(id="progress-test", request=RenderRequest(surah=1, fromAyah=1, toAyah=1, withLight=True, archivalMaster=True))
    observed = []
    for stage, label, frac in [
        ("encode", "Encoding video", 1),
        ("verify", "Verifying output", 1),
        ("encode", "Encoding Light copy", 0),
        ("encode", "Encoding Light copy", 1),
        ("encode", "Encoding archival master", 0),
        ("encode", "Encoding archival master", 1),
    ]:
        _update(job, stage, label, frac)
        observed.append(job.progress)
    assert observed == sorted(observed)
    assert observed[0] < 0.6
    assert observed[3] < observed[-1] < 1


def test_cancellation_cannot_be_overwritten_by_progress():
    job = Job(id="cancel-test", request=RenderRequest(surah=1, fromAyah=1, toAyah=1), state="canceled", stage="Canceled", cancel_requested=True)
    with pytest.raises(JobError):
        _update(job, "encode", "Encoding video", 0.8)
    assert job.stage == "Canceled"
    assert job.progress == 0
