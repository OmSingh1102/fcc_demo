---
title: Vietnamese chip ID card (CCCD / Căn cước)
kind: document
countries: VNM
document: National ID card
used_by: reader, decision, checks
date_order: day first
reader_note: 12-digit personal identification number (digits 1-3 the province code, digit 4 the sex and century, digits 5-6 the birth year's last two digits); valid until the 14th, 25th, 40th or 60th birthday and with no expiry after 60; a three-line MRZ on the back; the name family-name first with diacritics.
fields: Document number, Full name, Date of birth, Sex, Nationality, Place of origin, Place of residence, Date of expiry
number_format: [0-9]{12}
number_note: 12 digits
rejects_on: expired, image_signs
photo_tips: the front of the card, with your photo and the 12-digit number; the chip side is not needed
---
Source: Vietnam's Ministry of Public Security and the Law on Identification (2023, in force from 1 July 2024) for the CCCD and Căn cước cards; ICAO Doc 9303 Part 5 for the MRZ on the back. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Card size, with a chip. Căn cước công dân (CCCD); renamed Căn cước from 1 July 2024, when the new card stopped printing the place of residence on its face (it is in the chip). The old paper ID cards (CMND, 9 or 12 digits) are no longer valid.

## The number
| Digits | Meaning |
|---|---|
| 1-3 | the province where the birth was registered |
| 4 | sex and century: 0 male, 1 female born 1900-1999; 2 male, 3 female born 2000-2099 |
| 5-6 | the last two digits of the birth year |
| 7-12 | a serial |

## Rules
- The card runs to the holder's 14th, 25th, 40th or 60th birthday, whichever comes next (a card issued within two years of one runs to the following one), and has no expiry after 60. The 14th birthday was added by the Law on Identification from 1 July 2024; a card issued before then runs to the date it prints.
- The same number is on the holder's passport; it is their tax number since 1 July 2025 and their social insurance number since 1 August 2025.
- Cards issued before July 2025 show the old provinces and districts (see the Vietnamese addresses entry): not a discrepancy.

## Signs of a fake
- A 4th digit that does not fit the sex and birth year printed; 5th and 6th digits that are not the birth year; an expiry date on the card of a holder over 60.
