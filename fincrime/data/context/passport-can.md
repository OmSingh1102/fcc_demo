---
title: Canadian passport
kind: document
countries: CAN
document: Passport
used_by: reader, decision, checks
reader_note: number of 2 letters and 6 digits (AB123456); labels in English and French, months in both (JAN/JAN); place of birth as the town with a province or country code; runs 5 or 10 years for adults (the holder chooses) and 5 years under 16.
fields: Surname, Given names, Document number, Nationality, Date of birth, Sex, Place of birth, Date of issue, Date of expiry, Issuing authority
number_format: [A-Z]{2}[0-9]{6}
number_note: 2 letters and 6 digits
valid_years: 5, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: Immigration, Refugees and Citizenship Canada (canada.ca), which runs Passport Canada; ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Dark blue booklet, CANADA on the cover; code CAN. Issued by Passport Canada (the authority line names the office, such as GATINEAU or MISSISSAUGA).

## What it prints
| Field | How it prints |
|---|---|
| Passport No. / N° de passeport | 2 letters, 6 digits |
| Nationality / Nationalité | CANADIAN/CANADIENNE |
| Sex / Sexe | M, F or X |
| Place of birth / Lieu de naissance | the town and a code (TORONTO CAN, PARIS FRA) |

## Rules
- Adults: 5 or 10 years, as they ask. Under 16: 5 years.
- X for sex is a valid entry, not a misread.

## Signs of a fake
- A number not in the 2-letter, 6-digit form; a span other than 5 or 10 years.
