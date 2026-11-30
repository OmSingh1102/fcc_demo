---
title: Escalation, EDD and service levels
kind: rules
countries: *
used_by: checks
fraud_action: escalate
edd_on: Possible match, True match
us_person_check: yes
pep_approver: L2
sla_hours: 48
sla_edd_days: 14
qc_closed_pct: 10
---
The client's process after the checks: what the console never decides alone, who it goes to, and how long each step may take. The header lines decide; the words below explain them.

Source: the client's FinCrime SOP (version 2, August 2026): the roles matrix, the service levels, Data Confirming and Data Screening with the EDD pipeline. Written for the demo; not yet reviewed by the client's compliance team.

## A fake ID goes to the escalation PIC
- A fraudulent ID (forged, AI-generated, tampered, a screen capture or copy, or another person's document) is not rejected by the console: it goes to the escalation PIC, an L2 senior investigator, with what the checks found and a suggested fraud typology. Nobody is screened, and the customer is told nothing yet.
- The PIC confirms it (the case closes as Rejected, the customer gets the message without the reason, and the Fraud Tracker keeps the typology) or finds it is not fraud (the case goes on: screened, with a person).
- fraud_action: escalate. Write reject to let the console reject a fake by itself.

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
