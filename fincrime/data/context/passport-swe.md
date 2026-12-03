---
title: Swedish passport
kind: document
countries: SWE
document: Passport
used_by: reader, decision, checks
reader_note: number of 8 digits; prints the holder's personal identity number (personnummer, YYMMDD-NNNN) and height; runs 5 years from age 12 and 3 years under 12.
fields: Surname, Given names, Document number, Nationality, Date of birth, Personal / national number, Sex, Place of birth, Date of issue, Issuing authority, Date of expiry
number_format: [0-9]{8}
number_note: 8 digits
valid_years: 3, 5
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: the Swedish Police Authority (polisen.se), which issues Swedish passports; ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Burgundy booklet, SVERIGE on the cover; code SWE. Issued by the Swedish Police Authority (Polismyndigheten).

## What it prints
| Field | How it prints |
|---|---|
| Passnummer / Passport No. | 8 digits |
| Personnummer / Personal ID No. | YYMMDD-NNNN: the date of birth, then four digits, the last a check digit |
| Nationalitet / Nationality | SVENSK / SWEDISH |
| Längd / Height | in centimetres |

## Rules
- 5 years from age 12, adults included; 3 years under 12 (since August 2021).
- The personal identity number begins with the date of birth: one that does not is a sign of alteration, or of a misread.

## Signs of a fake
- A number that is not 8 digits; a span other than 3 or 5 years; a personal identity number that does not start with the printed date of birth.
