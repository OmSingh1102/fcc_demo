---
title: French ID card (carte nationale d'identité)
kind: document
countries: FRA
document: National ID card
used_by: reader, decision, checks
date_order: day first
reader_note: two designs are in use: the credit-card size card since 2021 (a 9-character number, a 3-line MRZ on the back) and the older laminated card (a 12-digit number, a 2-line MRZ of 36 characters, not the passport format); the married name is printed as "ép." (épouse) or "Nom d'usage" beside the birth surname; dates DD MM YYYY.
fields: Document number, Surname, Given names, Sex, Date of birth, Place of birth, Nationality, Date of expiry
number_format: [0-9]{12}|[A-Z0-9]{9}
number_note: 9 letters and digits on the card issued since 2021; 12 digits on the older laminated card
valid_years: 10, 15
rejects_on: image_signs
photo_tips: the side of the ID card with your photo and name, laid flat in good light, with nothing over it
---
Source: service-public.fr and the ANTS on the carte nationale d'identité; ICAO Doc 9303 Part 5 for the MRZ of the card issued since 2021. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- "RÉPUBLIQUE FRANÇAISE" and "CARTE NATIONALE D'IDENTITÉ" across the top. Since 2021: credit-card size, a chip, the MRZ (3 lines) on the back. Before: a larger laminated card with a 2-line zone on the front.

## What it prints
- Surname, the married or usage name if any ("ép." for épouse, "Nom d'usage"), given names separated by commas, sex, date and place of birth, nationality FRA, the card number, the expiry date.

## Rules
- The card issued since 2021 runs 10 years.
- An older laminated card issued to an adult between 2 January 2004 and 31 December 2013 is valid for 15 years, though it prints 10: the extra 5 years apply by law with no new date on the card. An old card whose printed expiry has passed may therefore still be valid: an analyst checks the issue date before treating it as expired. That is why this entry does not reject an expired card by itself.
- A card issued to a minor runs 10 years, with no extension.

## Signs of a fake
- A 2021-design card with a 12-digit number, or an old laminated card with a 9-character one.
- A married name with no birth surname beside it.
