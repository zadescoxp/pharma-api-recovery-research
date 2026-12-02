# §6 Knowledge base and feasibility — method draft (P2)

Placeholders in ⟨angle brackets⟩ are filled from `knowledge_base/data/processed/*_summary.json`
after the final run; every figure in this section is produced by `knowledge_base/run_pipeline.sh`.

## 6.1 Substance identity
Each ingredient string in the India catalogue (⟨1,716⟩ distinct names in ⟨366,144⟩ ingredient
rows) is mapped to a PubChem compound identifier (CID) and to WHO ATC codes. Names are first put
into INN spelling by two deterministic, logged rules: British "sulph" → "sulf", and a table of
⟨n⟩ known Indian-market variants (e.g. amoxycillin → amoxicillin, tazobactum → tazobactam). A
name is matched to PubChem only through an exact synonym hit; when a name matches several CIDs,
the CID whose PubChem title equals the name is chosen. ATC codes are taken only from WHO: the
WHO Collaborating Centre's ATC/DDD index, searched by substance name with exact-name matching,
and the WHO ATC deposit in PubChem. Salts inherit the ATC codes of their parent compound.

## 6.2 Evidence grading
Evidence is graded A, B or C before it is used (Table ⟨x⟩). Grade A is a peer-reviewed
experimental journal article on the same API (any salt); grade B covers reviews, conference
proceedings, pharmacopoeia and regulator documents, and identifier databases; grade C (grey
literature) is never stored. Grades are assigned by rule from the Crossref record type, not by
judgement. A reuse route is **supported** for an API only when at least one grade-A study tested
that API, taken from expired or unused finished product, for that use; otherwise it is a
**candidate**. Each knowledge-base row stores the DOI, the grade, the figure and a verbatim quote;
the build refuses any row whose quote is not found in the cached abstract, the open-access full
text, or the review-table row that cites the DOI. The search was systematic: five query
templates per API (recovery, corrosion, electroplating, upcycling, post-expiry stability) on
OpenAlex, logged with query string and date (`lit_search_log.csv`).

## 6.3 Hazard gate
The gate runs before any scoring and is a set of exact ATC-prefix rules (Table ⟨y⟩) in five
classes: antimicrobials (J01, J02, J04, J05, P01–P03 and the local anti-infective groups A01AB,
A07A, D01, D06, D10AF, G01, R02AB, S01A, S02A, S03A), cytotoxics and immunosuppressants (L01, L04;
NIOSH 2024 hazardous-drug list), hormones (H, G03, A14, L02, G02AD), biologics (J06, J07, A10A,
B01AB, B01AD, B02BD, B03XA, B05AA, L03, M09AB, A09A, A07FA, V01, and name rules for vaccines,
antibodies, enzymes and live microorganisms) and controlled substances (opioid, benzodiazepine,
barbiturate, Z-drug and stimulant ATC groups as a proxy for the NDPS schedules). A substance with
several ATC codes is excluded if any code matches; a product is excluded if any ingredient is.
Ingredients with no WHO ATC code and no name rule are excluded as *unclassified*, by the
precautionary principle, and reported separately from hazards.

## 6.4 Feasibility score
For products that pass the gate, each candidate reuse route r is scored as
F(p, r) = Σᵢ wᵢ · cᵢ(p, r), with seven criteria scaled to [0, 1]: stability after expiry (S),
matrix complexity (M), expected recovery yield (Y), purity the destination needs (P), volume
available (V), economic value (E) and destination evidence (D). Definitions and data sources are
in Table ⟨z⟩; a criterion with no evidence scores 0 rather than being imputed. Weights come from
an AHP pairwise comparison (Saaty scale): w = (S 0.268, M 0.099, Y 0.165, P 0.099, V 0.061,
E 0.040, D 0.268), λmax = 7.091, consistency ratio 0.011 (< 0.10).

## 6.5 Routing
Each product goes to exactly one of five routes: safe_disposal if the gate fails;
mineral_agriculture if every ingredient is an inorganic Ca, Mg, Zn, Fe or K salt; compost if
every ingredient is a vitamin (ATC A11); otherwise the (route, ingredient) pair with the best
evidence status (supported before candidate) and then the highest F, provided F ≥ 0.5, else
safe_disposal. The route, its status, F and the evidence DOIs are written to the shared record's
`assessment` block and hashed on the ledger.
