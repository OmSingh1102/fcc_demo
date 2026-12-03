---
title: German ID card (Personalausweis)
kind: document
countries: DEU
document: National ID card
used_by: reader, decision, checks
date_order: day first
reader_note: credit-card size; the front has the photo, name, birth name (GEB. if it differs), date and place of birth, nationality DEUTSCH, expiry and the 9-character card number; the back has the address, height, eye colour and a 3-line MRZ (TD1) whose nationality code is D, not DEU; dates DD.MM.YYYY.
fields: Document number, Surname, Given names, Date of birth, Place of birth, Nationality, Date of expiry, Address
number_format: [CFGHJKLMNPRTVWXYZ0-9]{9}
number_note: 9 characters, digits and the consonants C F G H J K L M N P R T V W X Y Z only (no vowels, nothing that looks like a digit)
valid_years: 6, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the front of the ID card (the side with your photo); if we ask for your address, the back as well
---
Source: Germany's Federal Ministry of the Interior (bmi.bund.de) on the ID card issued since November 2010; ICAO Doc 9303 Part 5 for its three-line MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- "BUNDESREPUBLIK DEUTSCHLAND" and "PERSONALAUSWEIS" (with "IDENTITY CARD" and "CARTE D'IDENTITÉ") across the top; credit-card size, issued since November 2010 (the older laminated card is larger and has expired by now).
- The MRZ is on the back: three lines of 30 characters, starting IDD.

## What it prints
- Front: surname, birth name if it differs (GEB. or "Geburtsname"), given names, date and place of birth, nationality, expiry date, the card number, the access number (CAN, 6 digits; not the card number).
- Back: the address, the date of issue and the issuing authority (a town's office), height, eye colour, religious or artist's name if any, and the MRZ.

## Rules
- Valid 10 years; 6 years when the holder was under 24 at issue.
- The card number is 9 characters, never a vowel; the 6-digit access number printed beside the photo is a different number.
- The MRZ writes umlauts as AE, OE, UE and ß as SS: MÜLLER on the front is MUELLER in the zone, the same name.
- The address is on the back only: a front-side photo cannot show it.

## Signs of a fake
- A card number with a vowel in it, or the access number given as the card number.
- An MRZ nationality of DEU (a genuine German card writes D).
