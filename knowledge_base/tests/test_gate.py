import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gate import classify_ingredient as c, gate_product  # noqa: E402


def cls(name, atc):
    return c(name, atc).hazard_class


def test_clean_small_molecules_pass():
    assert cls("metformin", ["A10BA02"]) is None
    assert cls("paracetamol", ["N02BE01"]) is None
    assert cls("losartan", ["C09CA01"]) is None
    assert cls("pregabalin", ["N03AX16"]) is None


def test_antimicrobials_excluded_any_code():
    assert cls("amoxicillin", ["J01CA04"]) == "antimicrobial"
    assert cls("metronidazole", ["A01AB17", "D06BX01", "G01AF01", "J01XD01", "P01AB01"]) == "antimicrobial"
    assert cls("albendazole", ["P02CA03"]) == "antimicrobial"


def test_priority_cytotoxic_over_hormone():
    assert cls("methotrexate", ["L01BA01", "L04AX03"]) == "cytotoxic"


def test_controlled_and_exceptions():
    assert cls("tramadol", ["N02AX02"]) == "controlled"
    assert cls("clonazepam", ["N03AE01"]) == "controlled"
    assert cls("codeine", ["R05DA04"]) == "controlled"
    assert cls("dextromethorphan", ["R05DA09"]) is None


def test_hormones_and_biologics():
    assert cls("methylprednisolone", ["H02AB04", "D07AA01"]) == "hormone"
    assert cls("insulin glargine", ["A10AE04"]) == "biologic"
    assert cls("lactobacillus", []) == "biologic"
    assert cls("serratiopeptidase", []) == "biologic"
    assert cls("rabies vaccine, human", []) == "biologic"


def test_unclassified_is_precautionary_fail():
    v = c("some herbal extract", [])
    assert v.hazard_class == "unclassified"
    g = gate_product([c("paracetamol", ["N02BE01"]), v])
    assert g == {"passed": False, "reason": "unclassified_ingredient",
                 "rule": "precautionary: ingredient could not be mapped to WHO ATC", "classes": []}


def test_product_with_any_hazard_fails():
    g = gate_product([c("paracetamol", ["N02BE01"]), c("tramadol", ["N02AX02"])])
    assert g["passed"] is False and g["reason"] == "controlled"
    assert gate_product([c("metformin", ["A10BA02"])])["passed"] is True


def test_combination_fallback_and_bli():
    assert cls("clavulanic acid", []) == "antimicrobial"
    assert c("imipenem", [], ["J01DH51"]).hazard_class == "antimicrobial"
    # own codes take precedence: metformin's combination codes are not consulted
    assert c("metformin", ["A10BA02"], ["A10BD02"]).hazard_class is None
    # combination codes alone that are not hazardous -> passes (not unclassified)
    assert c("lumefantrine-like", [], ["N02BE51"]).hazard_class is None
