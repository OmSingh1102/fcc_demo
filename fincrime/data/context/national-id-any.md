---
title: Any national ID card
kind: document
countries: *
document: National ID card
used_by: reader, decision
reader_note: a card the size of a bank card. Most issued since the 2000s carry a machine-readable zone (MRZ) on the back, three lines of 30 characters (format TD1); older cards and some countries' have none. Many cards carry two numbers: the card's own, which changes with each new card, and a personal number kept for life; a record may hold either. A card printed only in its own script (Arabic, Chinese, Cyrillic, Thai...) gives the name in that script; a Latin spelling of it is a transliteration. Dates in numbers are day first in most of the world, year first in China, Japan, Korea and Taiwan, and month first in the US.
fields: Surname, Given names, Date of birth, Document number
rejects_on: expired, mrz_differs, image_signs
photo_tips: the side of the ID card with your photo and name, laid flat in good light, with nothing covering it
---
Source: ICAO Doc 9303 Part 5 (ID cards with a three-line MRZ of 30 characters, TD1) and Part 3 (check digits; letters outside A to Z). Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

A country's own entry for its ID card, when there is one, comes before this one.

## How to recognise it
- The country's name and "identity card" in its own language (Carte d'identité, Personalausweis, Documento de identidad, Cédula de identidad, Carta d'identità, Dowód osobisty...), the photo, the name and the date of birth.
- The MRZ, when there is one: line 1 starts with I (or A or C), then the issuing country's three-letter code and the card number; line 2 holds the date of birth (YYMMDD), the sex, the expiry (YYMMDD) and the nationality; line 3 is SURNAME<<GIVEN<NAMES.

## Rules
- The MRZ's check digits follow the same standard as a passport's (weights 7, 3, 1). As on a passport, the MRZ drops diacritics and may cut a long name short: neither is a mismatch.
- How long a card runs depends on the country and the holder's age: 5, 10 and 15 years are common, and some countries have issued cards that never expire to older holders (Spain's DNI from 70, until a 2025 decree gave them an expiry date; those already issued are still in use). A card without an expiry date may be valid: only a printed expiry date that has passed rejects a card, and an analyst can reopen it.
- Many cards do not print the nationality, as only citizens hold them; it may be in the MRZ only.
- Some countries issue identity cards to foreign residents as well: the nationality then differs from the issuing country, and the names entry to use is the nationality's.

## Signs of a fake
- MRZ check digits that do not add up, or an MRZ that gives a different name, number or date of birth from the front.
- A card number whose length or pattern differs between the front and the MRZ.
- A photo or printed text that sits on top of the card's background pattern instead of in it.
