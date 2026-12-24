import json

from grounded import models


def test_the_installed_tokenizer_cuts_and_pads(tmp_path, monkeypatch):
    """A real tokenizer file, so that a new version of the library can't break the setup unnoticed."""
    words = {"[UNK]": 0, "[PAD]": 1, "how": 2, "many": 3, "days": 4}
    folder = tmp_path / "tiny"
    folder.mkdir()
    model = {"type": "WordLevel", "vocab": words, "unk_token": "[UNK]"}
    (folder / "tokenizer.json").write_text(
        json.dumps({"version": "1.0", "added_tokens": [], "pre_tokenizer": {"type": "Whitespace"}, "model": model})
    )
    monkeypatch.setattr(models, "MODEL_DIR", tmp_path)

    tokenizer = models.OnnxModel(models.ModelFile("someone/tiny", "main", "model.onnx"), max_tokens=3).tokenizer
    long, short = tokenizer.encode_batch(["how many days days days", "days"])

    assert long.ids == [2, 3, 4]
    assert short.ids[0] == 4 and short.attention_mask == [1, 0, 0]
