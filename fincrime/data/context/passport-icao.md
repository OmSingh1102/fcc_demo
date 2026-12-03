---
title: Any passport (ICAO 9303)
kind: document
countries: *
document: Passport
used_by: reader, decision
reader_note: a data page with a two-line machine-readable zone (MRZ) of 44 characters each. The MRZ carries no diacritics (a printed Ö may be O or OE there) and cuts a long name short: neither is a mismatch. Adults' passports usually run 10 years and children's 5; some countries issue 5 years to adults too.
fields: Surname, Given names, Document number, Nationality, Date of birth, Sex, Date of expiry
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: ICAO Doc 9303, Machine Readable Travel Documents: Part 3 (check digits; how letters outside A to Z are written in the MRZ) and Part 4 (the passport data page and its two-line MRZ, TD3). Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- A booklet; the data page carries the photo, the printed fields and, along the bottom, two lines of 44 characters: the machine-readable zone (MRZ, format TD3).
- Line 1: P, the issuing state's three-letter code, then SURNAME<<GIVEN<NAMES padded with <.
- Line 2: the number, nationality, date of birth (YYMMDD), sex, expiry (YYMMDD), an optional personal number, and five check digits.

## Rules
- The check digits follow one standard (weights 7, 3, 1): a wrong one means a misread character or a forged zone.
- The MRZ has no diacritics, apostrophes or hyphens: ÅSA may be AASA or ASA, O'BRIEN is OBRIEN, JEAN-LUC is JEAN<LUC. None of these is a mismatch with the printed name.
- A name too long for line 1 is cut short in the MRZ; the printed name is the full one.
- The MRZ's dates have two-digit years: take the century from the printed date.
- Validity: 10 years for adults in most countries, 5 for children; some countries issue 5 years to adults too (Sweden, from age 12). A span the country never issues is a warning sign.
- Germany's code is D (padded D<<), not DEU.

## Signs of a fake
- Check digits that do not add up; printed fields that differ from the MRZ.
- MRZ lines that are not exactly 44 characters, or not in the OCR-B typeface.
