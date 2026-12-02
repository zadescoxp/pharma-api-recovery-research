# Related work — capability comparison (draft for paper §3, P2)

Cells: ✓ = the capability is implemented and evaluated in the paper; ◐ = partial (named limit);
✗ = absent. Every cell was set from the paper's abstract, cached under
`knowledge_base/data/cache/evidence/`; the basis column quotes or paraphrases that abstract.

| Work | Layer | Identifi­cation | Trace­ability | Quantity tracking | Hazard gate | Reuse routing | Evidence grading | Basis (from abstract) |
|---|---|---|---|---|---|---|---|---|
| Debe et al., IEEE Access 2020, [10.1109/access.2020.3037363](https://doi.org/10.1109/access.2020.3037363) | Blockchain | ✗ | ✓ | ◐ | ◐ | ✗ | ✗ | Ethereum + IPFS for return and redistribution of unused drugs; returns "after approval by specialized entities" (fitness check, not hazard classes); one outcome only (resale/donation); tracks packs, not quantities tested/recovered. |
| Uddin, Int J Pharm 2021, [10.1016/j.ijpharm.2021.120235](https://doi.org/10.1016/j.ijpharm.2021.120235) | Blockchain | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | Hyperledger Fabric track-and-trace against counterfeits in the forward supply chain; no return/reuse flow. |
| Saistha & Sridevi, IJEER 2025, [10.37391/ijeer.130432](https://doi.org/10.37391/ijeer.130432) | OCR | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | YOLOv8 expiry-date recognition on 1,000 bottle images, F1 95.7%; identification only. |
| Pratama et al., ACS Omega 2020, [10.1021/acsomega.0c03878](https://doi.org/10.1021/acsomega.0c03878) | API recovery | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | 3 APIs recovered (58.7–73.1 wt %), high HPLC purity; one fixed route, no selection rule. |
| Yousefi Seyf et al., Org Process Res Dev 2025, [10.1021/acs.oprd.5c00093](https://doi.org/10.1021/acs.oprd.5c00093) | API recovery | ✗ | ✗ | ✗ | ✗ | ◐ | ✗ | 5 APIs, 47–81% recovery, ~100% purity; thermodynamic model selects the *solvent*, not the reuse destination. |
| Galindo-Leon et al., J Pharm Biomed Anal 2025, [10.1016/j.jpba.2025.117090](https://doi.org/10.1016/j.jpba.2025.117090) | API recovery | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | Metformin 37%, losartan 88% recovery; 12-month stability of recovered API; single route. |
| Abad-Grillo et al., Molecules 2024, [10.3390/molecules29204811](https://doi.org/10.3390/molecules29204811) | Chemical upcycling | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | Gabapentin/pregabalin extracted from expired products and converted to lactams; single route. |
| Vaszilcsin et al., Materials 2023, [10.3390/ma16165555](https://doi.org/10.3390/ma16165555) (review) | Industrial reuse | ✗ | ✗ | ✗ | ✗ | ✗ | ◐ | Compiles inhibition efficiencies of expired drugs by metal and medium; notes most authors did not check drug stability. |
| Lyon et al., J Pharm Sci 2006 (SLEP), [10.1002/jps.20636](https://doi.org/10.1002/jps.20636) | Stability | ✗ | ◐ | ✗ | ◐ | ✗ | ✓ | Lot-level testing decides extension of stockpiled lots (88% extended ≥1 yr); a test-based gate for use, not for reuse destinations. |
| **This framework** | All | ✓ (P1) | ✓ (P3) | ✓ (P3) | ✓ | ✓ | ✓ | OCR → dataset match → WHO-ATC hazard gate → AHP feasibility → five routes; every route labelled supported/candidate by graded evidence; ledger records units tested/recovered/left. |

**Reading of the table.** Prior work covers one layer each, at most two. No prior work combines a
hazard gate with a choice among several reuse destinations, and none grades the evidence behind a
reuse decision. That combination is the framework's claimed novelty.

Notes for the team
- The returned-drugs blockchain paper earlier cited as "Musamih et al. 2020" is by **Debe, Salah,
  Jayaraman and Arshad** (Crossref, doi above). Please correct the citation in CLAUDE.md and P3's draft.
- "F1000Research 2023/24, 91.1% precision" (audit) resolves to Koponen et al., F1000Research 2022,
  [10.12688/f1000research.124796.1](https://doi.org/10.12688/f1000research.124796.1), a *systematic
  review* of product-code recognition. P1: check whether 91.1% is a figure from one reviewed study
  before using it as the OCR baseline.
