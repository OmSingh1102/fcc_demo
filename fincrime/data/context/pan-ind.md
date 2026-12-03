---
title: PAN card
kind: document
countries: IND
document: PAN card
used_by: reader, decision, checks
date_order: day first
reader_note: 10 characters, five letters, four digits, one letter (ABCPE1234F); for a person the 4th letter is P and the 5th the first letter of the surname; prints the name, the father's name and the date of birth; no address and no expiry.
fields: Full name, Father's / spouse's name, Date of birth, Document number
number_format: [A-Z]{3}P[A-Z][0-9]{4}[A-Z]
number_note: five letters, four digits, one letter, with P in 4th place for a person (this console screens people)
rejects_on: image_signs
photo_tips: the front of the PAN card, with your photo, name, date of birth and the 10-character PAN all in the picture
---
Source: India's Income Tax Department (incometax.gov.in) for the PAN card and its 10-character number. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Permanent Account Number card, issued by the Income Tax Department, Government of India: a PVC card or an e-PAN (a PDF).

## The number
| Position | Meaning |
|---|---|
| 1-3 | letters in sequence |
| 4 | holder type: P person, C company, H Hindu undivided family, F firm, A association of persons, T trust, B body of individuals, L local authority, J artificial juridical person, G government |
| 5 | the first letter of the surname (a person) or of the name (others) |
| 6-9 | digits |
| 10 | a check letter |

## Rules
- An individual customer's PAN has P in 4th place; any other letter belongs to a company, a trust or another entity, so the check holds a customer's PAN to P (change number_format here when businesses are screened).
- No address and no expiry: a PAN never proves an address.
- A PAN must be linked to the holder's Aadhaar; since July 2023 an unlinked PAN is inoperative, unless the holder is exempt (a non-resident, a foreign citizen, someone aged 80 or over, or a resident of Assam, Jammu and Kashmir or Meghalaya).

## Signs of a fake
- A 4th letter other than P on an individual's card; a 5th letter that is not the surname's first letter.
