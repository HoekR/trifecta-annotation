"""INGR_* (Ingredients frame) must not make a food INGESTION (fix 4 Dec 2026)."""
from trifecta_annotation.adapters import inception_tsv as it
from trifecta_annotation.schemas import TrifectaFrame


def _sent(tokens):
    return it.AnnotatedSentence(1, " ".join(t[0] for t in tokens), [
        it.AnnotatedToken(token_id=f"1-{i}", begin=i * 10, end=i * 10 + len(w), surface=w, layers=layers)
        for i, (w, layers) in enumerate(tokens)])


def test_ingredient_with_cooking_verb_is_cooking_creation():
    s = _sent([("kook", ["COOKING_CREATION_LU"]), ("de", []), ("eieren", ["FOOD_LU", "INGR_Material_LU"])])
    food = s.tokens[2]
    assert it._infer_frame(s, food) == TrifectaFrame.COOKING_CREATION


def test_ingredient_alone_is_not_ingestion():
    s = _sent([("eieren", ["FOOD_LU", "INGR_Material_LU"]), ("en", []), ("melk", ["FOOD_LU", "INGR_Material_LU"])])
    assert it._infer_frame(s, s.tokens[0]) == TrifectaFrame.NONE


def test_real_ingestion_still_ingestion():
    s = _sent([("eet", ["INGESTION_LU"]), ("brood", ["FOOD_LU", "INGESTION_Food_Ingestible"])])
    assert it._infer_frame(s, s.tokens[1]) == TrifectaFrame.INGESTION


def test_ingr_product_not_filed_as_ingestion_patient():
    s = _sent([("eet", ["INGESTION_LU"]), ("pap", ["FOOD_LU", "INGR_Food_Product"])])
    assert "INGESTION_Food_Patient" not in it._collect_step_c(s, TrifectaFrame.INGESTION)


def test_multiline_sentence_text_is_joined_and_id_kept(tmp_path):
    tsv = tmp_path / "x.tsv"
    tsv.write_text(
        "#FORMAT=WebAnno TSV 3.3\n\n"
        "#Text=Neem eieren\n1-1\t0-4\tNeem\t_\t\n1-2\t5-11\teieren\t_\t\n\n"
        "#Text=boil the veal with\n#Text=please; so serve it up.\n"
        "2-1\t12-16\tboil\t_\t\n2-2\t21-25\tveal\tFOOD_LU\t\n",
        encoding="utf-8")
    s = it.parse_webanno_tsv(tsv)
    assert len(s) == 2
    assert s[1].text == "boil the veal with\nplease; so serve it up."
    assert s[1].sentence_id == 3  # old numbering: one id per #Text= line
