---
title: Australian passport
kind: document
countries: AUS
document: Passport
used_by: reader, decision, checks
reader_note: number of one or two letters and 7 digits (N1234567, PA1234567); dates printed DD MMM YYYY; place of birth as the town or the state; runs 10 years for adults and 5 years under 16.
fields: Surname, Given names, Document number, Nationality, Date of birth, Sex, Place of birth, Date of issue, Date of expiry, Issuing authority
number_format: [A-Z]{1,2}[0-9]{7}
number_note: one or two letters and 7 digits
valid_years: 5, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: the Australian Passport Office (passports.gov.au); ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; not yet checked against these sources or reviewed by compliance.

## How to recognise it
- Dark blue booklet, AUSTRALIA on the cover; code AUS. Issued by the Australian Passport Office (the authority line says AUSTRALIA).

## What it prints
| Field | How it prints |
|---|---|
| Passport No. | 1 or 2 letters, then 7 digits |
| Nationality | AUSTRALIAN |
| Sex | M, F or X |
| Place of birth | the town (MELBOURNE) or the state |

## Rules
- 16 and over: 10 years. Under 16: 5 years.
- X for sex is a valid entry, not a misread.

## Signs of a fake
- A number not in the letters-then-7-digits form; a span other than 5 or 10 years.
