from clover_lab.core.models import GenerationSettings, ReasoningMode, RuntimeSettings
from clover_lab.core.presets import list_presets, load_preset, save_preset


def test_preset_round_trip(tmp_path):
    path = save_preset(
        "Quality fixed seed",
        RuntimeSettings(context_size=32768, cpu_moe=True, reasoning=ReasoningMode.OFF, port=9123),
        GenerationSettings(temperature=0.2, seed=77),
        tmp_path,
    )
    assert path.exists()
    presets = list_presets(tmp_path)
    assert presets[0][0] == "Quality fixed seed"
    name, runtime, generation = load_preset(path)
    assert name == "Quality fixed seed"
    assert runtime.context_size == 32768
    assert runtime.reasoning is ReasoningMode.OFF
    assert runtime.port == 9123
    assert generation.seed == 77
