---
title: Indian passport
kind: document
countries: IND
document: Passport
used_by: reader, decision, checks
date_order: day first
reader_note: number of a letter and 7 digits; dates printed DD/MM/YYYY; the surname may be blank for a holder with one name (not a missing field); the father's, mother's and spouse's names and the address are on the last page, not the data page; runs 10 years for adults, and 5 years or until 18 for minors (from 15 a minor may choose 10 years).
fields: Surname, Given names, Document number, Nationality, Sex, Date of birth, Place of birth, Place of issue, Date of issue, Date of expiry
number_format: [A-Z][0-9]{7}
number_note: a letter and 7 digits
valid_years: 0-5, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the page with your photo (not the last page, which has your address), laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: India's Ministry of External Affairs (Passport Seva, passportindia.gov.in); ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Dark blue booklet (ordinary passport); code IND; nationality INDIAN. Issued by a Regional Passport Office, named under Place of issue.

## What it prints
| Page | Fields |
|---|---|
| Data page | Type, Country code, Passport No., Surname, Given name(s), Nationality, Sex, Date of birth, Place of birth, Place of issue, Date of issue, Date of expiry |
| Last page | Name of father or legal guardian, mother, spouse; Address; old passport number; File number |

## Rules
- Adults: 10 years. Minors: 5 years or until they turn 18, whichever comes first, so a minor's passport can run under 5 years; from 15 to 18 a minor may choose a 10-year passport instead.
- A holder with a single name has an empty Surname: screen the given name alone and do not treat the empty surname as missing.
- Many given names carry the father's name (BHAVESH MAHESHKUMAR): see the Indian names entry.
- The address is the last page's: comparing addresses on the data page alone finds nothing.

## Signs of a fake
- A number that is not one letter and 7 digits; a span outside the ranges above.
