---
title: Any driving licence
kind: document
countries: *
document: Driving licence
used_by: reader, decision
reader_note: a card. Most licences outside North America follow one numbered layout (ISO 18013 and the EU model): 1 surname, 2 given names, 3 date and place of birth, 4a date of issue, 4b date of expiry, 4c issuing authority, 4d a personal number (some countries only), 5 the licence number, 8 the address (some countries only), 9 the vehicle categories. US and Canadian licences name the state or province at the top and carry a barcode on the back. A licence does not print the holder's nationality and is no proof of it.
fields: Surname, Given names, Date of birth, Document number
rejects_on: expired, image_signs
photo_tips: the front of your driving licence, with your photo and name, laid flat in good light, with nothing covering it
---
Source: ISO/IEC 18013-1 (the ISO driving licence and its numbered fields) and the EU's driving licence directive (Directive 2006/126/EC). Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

A country's own entry (UK, US), when there is one, comes before this one.

## How to recognise it
- The country's or state's name, "driving licence" in its language (Führerschein, Permis de conduire, Permiso de conducción, Licencia de conducir, Patente di guida, Prawo jazdy...), the photo, and on the back the vehicle categories (A, B, C...) with their dates.
- EU licences: a blue band with the EU stars and the country's code (D, F, E, I, PL...) at the top left, and the fields numbered as above.

## Rules
- Field 3 is the date of birth with the place of birth after it. Dates are day first outside North America, month first in the US.
- Field 4b is the card's own expiry; each category on the back has its own dates. Whether the card has expired is read from 4b.
- The licence number (5) is not the personal number (4d): a record may hold either.
- Most licences have no MRZ. The address (8) is printed in some countries only, so a licence without one is normal.
- A licence may print fewer given names than the holder's passport: a missing middle name is not a mismatch.

## Signs of a fake
- Numbered fields out of order or missing on an EU-model card; a licence number whose format differs between the front and the back.
- A category issued before the age at which the country lets people drive it.
