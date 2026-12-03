---
title: UK driving licence
kind: document
countries: GBR
document: Driving licence
used_by: reader, decision, checks
date_order: day first
reader_note: a pink photocard issued by the DVLA (Northern Ireland: DVA); fields are numbered as on every EU-format licence (1 surname, 2 given names, 3 date and place of birth, 4a issue date, 4b expiry date, 4c issuing authority, 5 driver number, 8 address, 9 categories); dates DD.MM.YYYY; no MRZ.
fields: Document number, Surname, Given names, Date of birth, Place of birth, Date of issue, Date of expiry, Issuing authority, Address
number_format: [A-Z9]{5}[0-9]{6}[A-Z9]{2}[0-9][A-Z0-9]{2}([0-9]{2})?
number_note: 16 characters (surname, date of birth, initials, a digit and two check characters), sometimes followed by a 2-digit issue number
number_check: dvla
valid_years: 3, 10
rejects_on: expired, image_signs
photo_tips: the front of the photocard licence (the side with your photo), laid flat; the old paper counterpart is not needed
---
Source: the DVLA (gov.uk) and, for Northern Ireland, the DVA; the numbered fields follow the EU licence format (Directive 2006/126/EC). Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- A pink card in the EU driving licence format, "DRIVING LICENCE" and "UK" across the top, the holder's photo on the left, fields numbered 1 to 9.
- Great Britain's licences are issued by the DVLA, Northern Ireland's by the DVA (their driver numbers are 8 digits instead).

## What it prints
- 1 surname, 2 given names, 3 date and place of birth, 4a date of issue, 4b expiry of the photocard, 4c the issuing authority, 5 the driver number, 7 signature, 8 address, 9 the vehicle categories.
- The driver number carries the holder's details: the first five letters of the surname (padded with 9), then the date of birth as six digits (the decade digit, the month with 50 added for a woman, the day, the year digit), then the first two initials (padded with 9), a digit and two check characters.

## Rules
- The photocard is renewed every 10 years; from age 70 the licence runs 3 years at a time.
- The driver number's digits must match the date of birth printed in field 3: a licence whose number does not carry the holder's date of birth is not the holder's (or not genuine).
- Since 8 June 2015 a licence from Great Britain has no paper counterpart: a customer does not need to send one.
- The address in field 8 can be out of date (a driver must tell the DVLA when they move, but many do not).

## Signs of a fake
- A driver number whose date-of-birth digits or surname letters do not match fields 1 and 3.
- A provisional licence (green) presented as a full one is still an identity document; a counterfeit often gets the green and pink shades or the hologram wrong.
