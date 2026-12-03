---
title: Any residence permit
kind: document
countries: *
document: Residence permit
used_by: reader, decision
reader_note: a card one country issues to a citizen of another: the issuing country and the nationality differ, and the holder's names follow the nationality's conventions. EU permits follow one model: a card with a three-line MRZ on the back and, on the front, the type of permit and remarks (work allowed, family member...). The US Permanent Resident Card (green card) carries a three-line MRZ starting C1USA (C2USA for a commuter living in Canada or Mexico), the USCIS number and a category code. Dates follow the issuing country's order.
fields: Surname, Given names, Date of birth, Nationality, Document number, Date of expiry
rejects_on: expired, mrz_differs, image_signs
photo_tips: the side of the residence permit with your photo and name, laid flat in good light, with nothing covering it
---
Source: ICAO Doc 9303 Part 5 (the card and its three-line MRZ); the EU's uniform residence permit (Council Regulation (EC) No 1030/2002); USCIS for the US Permanent Resident Card (Form I-551). Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- "Residence permit" in the issuing country's language (Aufenthaltstitel, Titre de séjour, Permiso de residencia, Permesso di soggiorno, Karta pobytu...), the type of permit, the holder's nationality and the remarks.

## Rules
- The nationality printed is the holder's, not the issuing country's: the holder's name is read with the nationality's names entry, the address with the issuing country's addresses entry.
- The card runs as long as the permission, often 1 to 5 years. A permanent status still has a card that expires: a green card every 10 years (2 for a conditional one), while the status itself does not.
- A residence permit is not a travel document: a record may list the holder's passport instead, with another number.

## Signs of a fake
- A nationality the same as the issuing country: a country does not issue its own citizens a residence permit.
- MRZ check digits that do not add up; a card valid for longer than the issuing country grants.
