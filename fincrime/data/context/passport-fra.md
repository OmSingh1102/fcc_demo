---
title: French passport
kind: document
countries: FRA
document: Passport
used_by: reader, decision, checks
reader_note: number of 9 characters, two digits, two letters and five digits (12AB34567); labels in French and English; also prints the holder's height and eye colour; runs 10 years for adults and 5 years for minors.
fields: Surname, Given names, Document number, Nationality, Date of birth, Place of birth, Sex, Date of issue, Date of expiry, Issuing authority
number_format: [0-9]{2}[A-Z]{2}[0-9]{5}
number_note: two digits, two letters and five digits
valid_years: 5, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: service-public.fr and the ANTS (Agence nationale des titres sécurisés) for the French passport; ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Burgundy booklet, RÉPUBLIQUE FRANÇAISE on the cover; code FRA. Issued by a préfecture, which the authority line names.

## What it prints
| Field | How it prints |
|---|---|
| Passeport n° / Passport No. | 9 characters: 2 digits, 2 letters, 5 digits |
| Nom / Surname, Prénoms / Given names | in capitals; several given names separated by commas |
| Nationalité / Nationality | FRANÇAISE |
| Taille / Height, Couleur des yeux / Colour of eyes | the holder's |
| Autorité / Authority | the préfecture that issued it |

## Rules
- Adults: 10 years. Minors (under 18): 5 years.
- A name of use (a married name, "épouse" or "nom d'usage") may print beside the birth surname: the birth surname is the holder's name, the other a name of use. A watchlist record under either is the same person's name.

## Signs of a fake
- A number not in the 2-digit, 2-letter, 5-digit form; a span other than 5 or 10 years.
