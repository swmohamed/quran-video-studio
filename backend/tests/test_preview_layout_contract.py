from app.models.schemas import TextSettings
from app.renderer.text import Layout, layout_contract


def test_layout_contract_exposes_fixed_selection_geometry():
    layout = Layout(10, 20, 100, 200, 30, 140, 68.0, 40.0, 18)
    result = layout_contract(layout, TextSettings(), 1080, 1920, 1.0)
    assert result["fixedForSelection"] is True
    assert result["card"] == {"left": 10, "top": 20, "width": 100, "height": 200}
    assert result["fonts"]["arabic"]["size"] == 68.0
