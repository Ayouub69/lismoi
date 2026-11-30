from app.textprep import make_title, normalize_text
from app.tts.chunking import chunk_text


def test_normalize_joins_lines_and_dehyphenates():
    raw = "Ceci est un docu-\nment de test qui\ncontinue ici.\n\n12\n\nNouveau paragraphe."
    out = normalize_text(raw)
    assert out == "Ceci est un document de test qui continue ici.\n\nNouveau paragraphe."


def test_normalize_keeps_bullets_separate():
    raw = "Liste :\n- premier point\n- second point"
    out = normalize_text(raw)
    assert out.split("\n\n") == ["Liste :", "- premier point", "- second point"]


def test_make_title_cleans_filenames():
    assert make_title("Contrat_de_bail_2026.pdf") == "Contrat de bail 2026"
    assert make_title("") == "Document"
    assert make_title("x" * 100).endswith("…")


def test_chunk_text_respects_limit_and_order():
    paragraphs = [f"Paragraphe {i}. " + "Phrase de remplissage numéro un. " * 6 for i in range(8)]
    text = "\n\n".join(paragraphs)
    chunks = chunk_text(text, 300)
    assert all(len(c) <= 300 for c in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")
    assert chunks[0].startswith("Paragraphe 0.")


def test_chunk_text_splits_very_long_sentence():
    text = "mot " * 500
    chunks = chunk_text(text, 120)
    assert len(chunks) > 10
    assert all(len(c) <= 120 for c in chunks)
