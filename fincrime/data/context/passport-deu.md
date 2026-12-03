---
title: German passport
kind: document
countries: DEU
document: Passport
used_by: reader, decision, checks
reader_note: number of 9 characters from the letters C F G H J K L M N P R T V W X Y Z and the digits (no vowels); the code and the MRZ print D, not DEU; a birth name may follow the surname (GEB. MÜLLER); runs 10 years from age 24 and 6 years under 24.
fields: Surname, Given names, Document number, Nationality, Date of birth, Sex, Place of birth, Date of issue, Issuing authority, Date of expiry
number_format: [CFGHJKLMNPRTVWXYZ][CFGHJKLMNPRTVWXYZ0-9]{8}
number_note: 9 characters, a letter first, from C F G H J K L M N P R T V W X Y Z and the digits
valid_years: 6, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: Germany's Federal Ministry of the Interior (bmi.bund.de) for the German passport; ICAO Doc 9303 Parts 3 and 4 for its MRZ, where Germany's code is D. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Burgundy booklet, EUROPÄISCHE UNION / BUNDESREPUBLIK DEUTSCHLAND on the cover. Its code is D (the one country whose code is not three letters), in the MRZ too: D<<, not DEU.

## What it prints
| Field | How it prints |
|---|---|
| Pass-Nr. / Passport No. | 9 characters: no vowel and no B, D, Q or S, so no letter is taken for a digit |
| Name / Surname | may carry the birth name after it: GEB. (geboren) MÜLLER |
| Staatsangehörigkeit / Nationality | DEUTSCH |
| Behörde / Authority | the town's office that issued it (Stadt München) |

## Rules
- 24 and over at issue: 10 years. Under 24: 6 years.
- The birth name (geb.) is the same person's earlier surname: a watchlist record under it is no different name.
- Umlauts transliterate in the MRZ as AE, OE, UE (MÜLLER is MUELLER), ß as SS.

## Signs of a fake
- A vowel, a B, D, Q or S in the number; a span other than 6 or 10 years; DEU where D belongs.
