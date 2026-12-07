---
title: Escalation, EDD and service levels
kind: rules
countries: *
used_by: checks
fraud_action: reject then review
edd_on: Possible match, True match
us_person_check: yes
pep_approver: L2
sla_hours: 48
sla_edd_days: 14
qc_closed_pct: 10
escalation_pic: L2
edd_pic: EDD, L2
skopenow_by: L1, L2
qc_by: QC
payout_by: L2
fraud_typologies: Forgery, AI-generated, Tampered document, Forged data, Screen capture or copy, Another person's document, Synthetic identity, Declined by the ID vendor, Other
typology_of: image_signs = Screen capture or copy; altered = Tampered document; mrz_digits = Forged data; mrz_differs = Forged data; context = Forged data; ai_review = Forgery; didit = Declined by the ID vendor; across = Another person's document; poa = Tampered document
skopenow_compare: Name, Relatives and connections, Location history, Public records
qc_errors: Wrong outcome, Missed hit, Rationale missing or weak, Wrong risk, Document not checked, Process not followed
---
The client's process after the checks: what the console never decides alone, who it goes to, and how long each step may take. The header lines decide; the words below explain them.

Source: the client's FinCrime SOP (version 2, August 2026): the roles matrix, the service levels, Data Confirming and Data Screening with the EDD pipeline. Written for the demo; not yet reviewed by the client's compliance team.

## A fake ID is rejected, and the escalation PIC reviews it
- A fake the ID checks find (what the fraud entry counts as fraud: printed details that differ from the MRZ, a screen capture or copy, and the rest it lists; Didit's decline when Settings rejects on it) is rejected by the console at once. The customer is told only that their identity could not be verified, never what gave it away. Nobody is screened.
- The rejection then goes to the escalation PIC, an L2 senior investigator, with what the checks found and a suggested fraud typology. The PIC confirms it (the case stays Rejected and the Fraud Tracker keeps the typology) or finds it is not fraud (the case is reopened: screened, with a person).
- Another person's document, and an edited proof of address, still go to the PIC first and are not rejected by the console: either application may be the genuine one.
- fraud_action: reject then review. This turns round the client's SOP, where a fake goes to the PIC before any rejection: our L2's ask was that fake or invalid IDs are rejected automatically. Write escalate for the client's order (the PIC first, the customer told nothing until the PIC decides), or reject to let the console reject a fake with no review.

## A possible or true match goes on to EDD
- edd_on: once every hit has an outcome, a case with a possible match or a true match (a medium or high risk hit) does not close at L1.
- A US person (a US document or US nationality) first gets a SKOPENOW report (us_person_check): L1 compares the name, relatives and connections, location history and public records. Cleared: the case closes as Approved. Inconclusive: EDD.
- Anyone else goes straight to EDD: the EDD PIC investigates (the watchlist record, open sources, the SKOPENOW report) and approves or rejects, and may recommend a SAR/STR to the MLRO.
- A PEP is approved only by L2 or the MLRO (pep_approver). An EDD investigator without that level recommends; L2 approves.

## Service levels
- sla_hours: confirming the data and screening the name, 48 hours from intake (L1).
- sla_edd_days: an EDD escalation, 14 days from the escalation (L2 / the EDD PIC).

## QC
- qc_closed_pct: the share of closed cases (L1's, L2's and the console's own) the QC lead reviews. The SOP asks for 10 to 15%. Each case is in or out of the sample for good (drawn from its case number), so the sample does not change while the QC lead works through it.

## Who does each step
- escalation_pic: the levels that decide an escalation (a suspected fake ID, or an ID and a proof of address both from a restricted country). The SOP's escalation PIC is a Level 1.5 / L2 senior investigator.
- edd_pic: the levels that decide an EDD case (the EDD PIC; L2 may decide too).
- skopenow_by: the levels that record a SKOPENOW report (Data Screening: L1).
- qc_by: the levels that review the QC sample.
- payout_by: the levels that decide a payout whose name is not the verified customer's (L1 escalates it; the screening guidance has L2 reject it, or allow it with the reason).
- Each case keeps the levels it was given when the step began, so a change here applies to the next escalation, not to one already open.

## The choices on the forms
- fraud_typologies: the fraud typologies the escalation PIC chooses from, as the Fraud Tracker records them.
- typology_of: the typology suggested for each finding a fake ID is escalated on (finding = typology, separated by ';'). The findings: image_signs (a screen capture or copy), altered (edited), mrz_digits and mrz_differs (the MRZ), context (the document's own rules), ai_review (the AI's fraud review), didit (the ID vendor's decline), across (another person's document), poa (an edited proof of address). A finding not listed suggests Other.
- skopenow_compare: what L1 compares the SKOPENOW report on; a match is cleared only once every one is ticked.
- qc_errors: what a QC error can be, for coaching the analyst.
